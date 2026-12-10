"""公開サービス ConditionsService: 入力検証、並行取得、キャッシュ方針、組み立ての調停。

他領域から呼ばれる唯一の入口。既定の時計は ``app.core.time.now_jst``。

- 入力検証（要件 1.3〜1.6）: 外部呼び出しとキャッシュ参照の前に、期間順序 → 期間範囲
  （今日〜3 日後、今日は時計の Asia/Tokyo の暦日）→ 日本周辺範囲 → 地点コード形式の順に検証し、
  ``ConditionsQueryError`` を送出する。引数だけを使い、釣り場の情報は参照しない（要件 1.7）
- 予報ロード（Forecast / Marine。要件 2.2, 7.1, 7.3, 7.6, 8.2, 8.3, 8.5）: 丸め座標（キーは
  ``coord_key``）と取得窓「今日〜3 日後」で扱う。``evaluate_freshness`` が FRESH なら保存本文を
  パースして使い、そうでなければ丸め座標・取得窓で 1 回だけ取得し、パース成功時だけ保存する。
  取得またはパースに失敗したら、STALE_USABLE の保存（パースできるもの）を ``is_stale=True`` で使い、
  それもなければ欠損にする。保存済み本文のパースに失敗したエントリは使わない
- 失敗は例外にせず ``SourceLoad`` に変換する。``message`` は短い理由
  （``"timeout"``、``"rate_limited (429)"``、``"invalid format"`` など）
- キャッシュは同期セッションで動くため、読み書きは ``anyio.to_thread.run_sync`` でスレッドに逃がす
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

import anyio
import anyio.to_thread

from app.conditions.assembler import SourceLoad
from app.conditions.cache import (
    ConditionsCache,
    ForecastCacheEntry,
    Freshness,
    coord_key,
    evaluate_freshness,
)
from app.conditions.clients.errors import SourceFetchError
from app.conditions.clients.jma_tide import JmaTideTableClient
from app.conditions.clients.open_meteo import OpenMeteoClient
from app.conditions.domain.geo import is_within_japan_area, round_coord
from app.conditions.models import ConditionsQuery, ConditionsQueryError, SourceKind
from app.conditions.parsing.errors import SourceFormatError
from app.conditions.parsing.open_meteo import (
    ForecastSeries,
    MarineSeries,
    parse_forecast,
    parse_marine,
)
from app.conditions.settings import ConditionsSettings
from app.conditions.stations import TideStationRegistry
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE, TIDE_STATION_CODE_PATTERN
from app.core.time import JST, now_jst

# 受け付ける期間と取得窓: 今日（Asia/Tokyo）〜今日から 3 日後（要件 1.3）
MAX_DAYS_AHEAD: Final[int] = 3

INVALID_FORMAT_MESSAGE: Final[str] = "invalid format"

_STATION_CODE_RE: Final[re.Pattern[str]] = re.compile(TIDE_STATION_CODE_PATTERN)


@dataclass(frozen=True)
class FetchWindow:
    """予報の取得窓（キャッシュ単位）。今日〜今日から 3 日後（Asia/Tokyo）。"""

    start: date
    end: date

    @classmethod
    def for_today(cls, today: date) -> "FetchWindow":
        return cls(start=today, end=today + timedelta(days=MAX_DAYS_AHEAD))


class ConditionsService:
    """条件データの公開サービス。"""

    def __init__(
        self,
        *,
        settings: ConditionsSettings,
        cache: ConditionsCache,
        open_meteo: OpenMeteoClient,
        jma: JmaTideTableClient,
        stations: TideStationRegistry,
        clock: Callable[[], datetime] = now_jst,
    ) -> None:
        self._settings = settings
        self._cache = cache
        self._open_meteo = open_meteo
        self._jma = jma
        self._stations = stations
        self._clock = clock

    # ------------------------------------------------------------------
    # 時計
    # ------------------------------------------------------------------

    def _now(self) -> datetime:
        """時計の現在時刻を Asia/Tokyo の aware 時刻で返す。"""
        return self._clock().astimezone(JST)

    # ------------------------------------------------------------------
    # 入力検証
    # ------------------------------------------------------------------

    def validate_query(
        self,
        *,
        lat: float,
        lon: float,
        start_date: date,
        end_date: date,
        tide_station_code: str | None = None,
        now: datetime | None = None,
    ) -> ConditionsQuery:
        """入力を検証し、要求値のエコーを返す。違反は ``ConditionsQueryError``。

        外部呼び出し・キャッシュ参照は行わない。``now`` を省略すると時計を読む。
        """
        if start_date > end_date:
            raise ConditionsQueryError(
                "invalid_date_order",
                f"start_date {start_date} is after end_date {end_date}",
            )

        today = (now.astimezone(JST) if now is not None else self._now()).date()
        window = FetchWindow.for_today(today)
        if start_date < window.start or end_date > window.end:
            raise ConditionsQueryError(
                "date_out_of_range",
                f"period {start_date}..{end_date} must be within "
                f"{window.start}..{window.end} (Asia/Tokyo)",
            )

        if not is_within_japan_area(lat, lon):
            raise ConditionsQueryError(
                "coordinate_out_of_range",
                f"coordinate ({lat}, {lon}) is outside lat {JAPAN_LAT_RANGE[0]}..."
                f"{JAPAN_LAT_RANGE[1]}, lon {JAPAN_LON_RANGE[0]}..{JAPAN_LON_RANGE[1]}",
            )

        if tide_station_code is not None and not _STATION_CODE_RE.fullmatch(tide_station_code):
            raise ConditionsQueryError(
                "invalid_station_code",
                f"tide_station_code {tide_station_code!r} must be 2 uppercase letters or digits",
            )

        return ConditionsQuery(
            lat=lat,
            lon=lon,
            start_date=start_date,
            end_date=end_date,
            tide_station_code=tide_station_code,
        )

    # ------------------------------------------------------------------
    # 予報ロード（Forecast / Marine）
    # ------------------------------------------------------------------

    async def load_forecasts(
        self, query: ConditionsQuery, now: datetime | None = None
    ) -> tuple[SourceLoad[ForecastSeries], SourceLoad[MarineSeries]]:
        """気象予報と海洋予報を並行してロードする。ソースの失敗は例外にしない。

        ``query`` は ``validate_query`` 済みであること。``now`` を省略すると時計を読む。
        """
        current = now.astimezone(JST) if now is not None else self._now()
        window = FetchWindow.for_today(current.date())
        forecast_results: list[SourceLoad[ForecastSeries]] = []
        marine_results: list[SourceLoad[MarineSeries]] = []

        async def run_forecast() -> None:
            forecast_results.append(
                await self._load_open_meteo(
                    SourceKind.FORECAST,
                    self._open_meteo.fetch_forecast,
                    parse_forecast,
                    query,
                    window,
                    current,
                )
            )

        async def run_marine() -> None:
            marine_results.append(
                await self._load_open_meteo(
                    SourceKind.MARINE,
                    self._open_meteo.fetch_marine,
                    parse_marine,
                    query,
                    window,
                    current,
                )
            )

        # 2 ソースを並行実行する（各ロードは取得・形式の失敗を SourceLoad に変換し、例外を出さない）
        async with anyio.create_task_group() as tg:
            tg.start_soon(run_forecast)
            tg.start_soon(run_marine)

        return forecast_results[0], marine_results[0]

    async def _load_open_meteo[T](
        self,
        source: SourceKind,
        fetch: Callable[[float, float, date, date], Awaitable[str]],
        parse: Callable[[str], T],
        query: ConditionsQuery,
        window: FetchWindow,
        now: datetime,
    ) -> SourceLoad[T]:
        """1 ソースを鮮度判定に従ってロードする（System Flows「予報キャッシュの鮮度判定」）。"""
        decimals = self._settings.cache_coord_decimals
        lat_key = coord_key(query.lat, decimals)
        lon_key = coord_key(query.lon, decimals)
        ttl = timedelta(minutes=self._settings.forecast_ttl_minutes)
        max_stale = timedelta(minutes=self._settings.max_stale_minutes)

        entry = await anyio.to_thread.run_sync(self._cache.get_forecast, source, lat_key, lon_key)
        freshness = (
            evaluate_freshness(entry, now, query.start_date, query.end_date, ttl, max_stale)
            if entry is not None
            else Freshness.UNUSABLE
        )
        cached_value: T | None = None
        if entry is not None and freshness is not Freshness.UNUSABLE:
            try:
                cached_value = parse(entry.body)
            except SourceFormatError:
                cached_value = None  # 壊れた保存は使わない（再取得へ）

        if entry is not None and freshness is Freshness.FRESH and cached_value is not None:
            return SourceLoad(
                value=cached_value, fetched_at=entry.fetched_at, is_stale=False, message=None
            )

        try:
            body = await fetch(
                round_coord(query.lat, decimals),
                round_coord(query.lon, decimals),
                window.start,
                window.end,
            )
            value = parse(body)
        except SourceFetchError as exc:
            failure = str(exc)
        except SourceFormatError:
            failure = INVALID_FORMAT_MESSAGE
        else:
            await anyio.to_thread.run_sync(
                self._cache.put_forecast,
                ForecastCacheEntry(
                    source=source,
                    lat_key_e=lat_key,
                    lon_key_e=lon_key,
                    window_start=window.start,
                    window_end=window.end,
                    fetched_at=now,
                    body=body,
                ),
            )
            return SourceLoad(value=value, fetched_at=now, is_stale=False, message=None)

        # 取得失敗: 許容期間内の保存があれば古いデータとして使う（要件 7.6）
        if entry is not None and cached_value is not None:
            return SourceLoad(
                value=cached_value, fetched_at=entry.fetched_at, is_stale=True, message=failure
            )
        return SourceLoad(value=None, fetched_at=None, is_stale=False, message=failure)
