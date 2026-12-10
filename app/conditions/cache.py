"""キャッシュの読み書きと鮮度判定（ConditionsCache）。

- 予報（Open-Meteo の気象予報・海洋予報）は、ソースと丸め座標の整数キーごとに 1 行を保存する。
  整数キーは必ず ``coord_key``（``round_coord`` の結果から作る）で求める
- 潮位表（気象庁）は地点・年ごとに 1 行。``ok`` は期限なしで再利用し、``not_found``（404）は
  ``tide_not_found_active`` が真の間だけ有効
- 同期セッションを使う。非同期の呼び出し側（ConditionsService）が ``anyio.to_thread.run_sync`` で
  スレッドに逃がす。通信失敗・タイムアウトは保存しない（呼び出し側の責務）
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Literal

from sqlalchemy.orm import Session, sessionmaker

from app.conditions.domain.geo import round_coord
from app.conditions.models import SourceKind
from app.conditions.orm import ForecastCacheRecord, TideTableCacheRecord
from app.core.db import session_scope
from app.core.time import ensure_aware

TideTableStatus = Literal["ok", "not_found"]

_FORECAST_SOURCES = frozenset({SourceKind.FORECAST, SourceKind.MARINE})
_TIDE_STATUSES: frozenset[str] = frozenset({"ok", "not_found"})


def coord_key(value: float, decimals: int) -> int:
    """座標を ``decimals`` 桁に丸めた値 × 10^decimals の整数キーを返す。

    生の座標に ``round()`` をかけると浮動小数の表現誤差でずれる（35.685 → 3568）ため、
    10 進の四捨五入を行う ``round_coord`` の結果から作る（35.685 → 3569）。
    """
    return int(round(round_coord(value, decimals) * 10**decimals))


@dataclass(frozen=True)
class ForecastCacheEntry:
    """保存済みの予報応答。``source`` は FORECAST または MARINE。"""

    source: SourceKind
    lat_key_e: int  # round_coord(lat, decimals) × 10^decimals
    lon_key_e: int
    window_start: date  # 取得窓の開始日（JST）
    window_end: date  # 取得窓の終了日（JST）
    fetched_at: datetime  # aware（保存は UTC、読み出しは Asia/Tokyo）
    body: str


@dataclass(frozen=True)
class TideTableCacheEntry:
    """保存済みの潮位表。``body`` は ``status="ok"`` のときだけ持つ。"""

    station_code: str
    year: int
    status: TideTableStatus
    fetched_at: datetime
    body: str | None

    def __post_init__(self) -> None:
        if self.status not in _TIDE_STATUSES:
            raise ValueError(f"invalid tide table cache status: {self.status!r}")
        if self.status == "ok" and self.body is None:
            raise ValueError("tide table cache entry with status 'ok' requires body")
        if self.status == "not_found" and self.body is not None:
            raise ValueError("tide table cache entry with status 'not_found' must not have body")


class Freshness(StrEnum):
    """予報キャッシュの鮮度。"""

    FRESH = "fresh"  # 保存期間内。外部に問い合わせずに使う
    STALE_USABLE = "stale_usable"  # 保存期間切れだが許容期間内。取得失敗時だけ古いデータとして使う
    UNUSABLE = "unusable"  # 窓が要求期間を包含しない、または許容期間切れ


class ConditionsCache:
    """キャッシュテーブルの読み書き。ORM エンティティは外に出さず DTO で受け渡す。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get_forecast(
        self, source: SourceKind, lat_key_e: int, lon_key_e: int
    ) -> ForecastCacheEntry | None:
        with session_scope(self._session_factory) as session:
            record = session.get(ForecastCacheRecord, (source.value, lat_key_e, lon_key_e))
            if record is None:
                return None
            return ForecastCacheEntry(
                source=SourceKind(record.source),
                lat_key_e=record.lat_key_e,
                lon_key_e=record.lon_key_e,
                window_start=record.window_start,
                window_end=record.window_end,
                fetched_at=record.fetched_at,
                body=record.body,
            )

    def put_forecast(self, entry: ForecastCacheEntry) -> None:
        """同一キー（ソース・緯度キー・経度キー）の行を上書きする。"""
        if entry.source not in _FORECAST_SOURCES:
            raise ValueError(f"forecast cache accepts only forecast/marine: {entry.source!r}")
        with session_scope(self._session_factory) as session:
            session.merge(
                ForecastCacheRecord(
                    source=entry.source.value,
                    lat_key_e=entry.lat_key_e,
                    lon_key_e=entry.lon_key_e,
                    window_start=entry.window_start,
                    window_end=entry.window_end,
                    fetched_at=entry.fetched_at,
                    body=entry.body,
                )
            )

    def get_tide_table(self, station_code: str, year: int) -> TideTableCacheEntry | None:
        with session_scope(self._session_factory) as session:
            record = session.get(TideTableCacheRecord, (station_code, year))
            if record is None:
                return None
            status: TideTableStatus = "ok" if record.status == "ok" else "not_found"
            return TideTableCacheEntry(
                station_code=record.station_code,
                year=record.year,
                status=status,
                fetched_at=record.fetched_at,
                body=record.body,
            )

    def put_tide_table(self, entry: TideTableCacheEntry) -> None:
        """同一キー（地点・年）の行を上書きする。"""
        with session_scope(self._session_factory) as session:
            session.merge(
                TideTableCacheRecord(
                    station_code=entry.station_code,
                    year=entry.year,
                    status=entry.status,
                    fetched_at=entry.fetched_at,
                    body=entry.body,
                )
            )


def evaluate_freshness(
    entry: ForecastCacheEntry,
    now: datetime,
    start: date,
    end: date,
    ttl: timedelta,
    max_stale: timedelta,
) -> Freshness:
    """保存済み予報の鮮度を判定する。

    窓が要求期間 ``start``〜``end`` を包含しない → UNUSABLE。経過 ≤ ``ttl`` → FRESH。
    経過 ≤ ``ttl + max_stale`` → STALE_USABLE。それ以外 → UNUSABLE。
    """
    if not (entry.window_start <= start and end <= entry.window_end):
        return Freshness.UNUSABLE
    age = ensure_aware(now) - ensure_aware(entry.fetched_at)
    if age <= ttl:
        return Freshness.FRESH
    if age <= ttl + max_stale:
        return Freshness.STALE_USABLE
    return Freshness.UNUSABLE


def tide_not_found_active(entry: TideTableCacheEntry, now: datetime, ttl: timedelta) -> bool:
    """404 記録が有効か（記録から ``ttl`` 未満）を返す。``ok`` の記録には False を返す。"""
    if entry.status != "not_found":
        return False
    return ensure_aware(now) - ensure_aware(entry.fetched_at) < ttl
