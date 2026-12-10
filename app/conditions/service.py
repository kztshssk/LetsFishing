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
- 全体の取得（要件 1.1, 4.1, 4.2, 5.1, 7.4, 7.5, 8.2, 8.4）: 時計は ``get_conditions`` で
  1 回だけ読み、入力検証 → 地点解決（``TideStationRegistry.resolve``）→
  Forecast・Marine・潮位表の 3 ロードを同じタスクグループで並行実行 → ``resolve_tide`` →
  ``assemble`` の順に行う
- 潮位表ロード: 要求期間に含まれる年（1〜2 年）ごとに、``ok`` の保存は期限なしで再利用し、
  有効な ``not_found`` の保存があれば外部を呼ばず ``STATION_NOT_PUBLISHED``、なければ取得する
  （404 → ``not_found`` を保存して ``STATION_NOT_PUBLISHED``、取得失敗 → ``FETCH_FAILED``、
  形式不正 → ``INVALID_FORMAT``。後の 2 つは保存しない）。地点がなければロードしない
- 既知の不足（ユーザー決定）: 気象庁の潮位を使うときの TIDE の ``fetched_at`` は None のまま
- ログ（Monitoring）: ロガー ``app.conditions`` に、外部呼び出しごとの source・丸め座標・所要時間・
  結果種別を INFO（失敗は WARNING）で記録する。ハンドラー・書式は設定しない
"""

import logging
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

import anyio
import anyio.to_thread

from app.conditions.assembler import SourceLoad, assemble
from app.conditions.cache import (
    ConditionsCache,
    ForecastCacheEntry,
    Freshness,
    TideTableCacheEntry,
    coord_key,
    evaluate_freshness,
    tide_not_found_active,
)
from app.conditions.clients.errors import SourceFetchError
from app.conditions.clients.jma_tide import JmaTideTableClient
from app.conditions.clients.open_meteo import OpenMeteoClient
from app.conditions.domain.geo import is_within_japan_area, round_coord
from app.conditions.domain.tide import JmaTideLoad, resolve_tide
from app.conditions.models import (
    ConditionsQuery,
    ConditionsQueryError,
    MarineConditions,
    SourceKind,
    TideFallbackReason,
)
from app.conditions.parsing.errors import SourceFormatError
from app.conditions.parsing.jma_tide import JmaTideDay, parse_jma_tide_text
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

logger = logging.getLogger("app.conditions")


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
        dates = _dates_between(query.start_date, query.end_date)
        forecast, marine, _ = await self._load_all(query, current, dates, None)
        return forecast, marine

    # ------------------------------------------------------------------
    # 全体の取得処理
    # ------------------------------------------------------------------

    async def get_conditions(
        self,
        *,
        lat: float,
        lon: float,
        start_date: date,
        end_date: date,
        tide_station_code: str | None = None,
    ) -> MarineConditions:
        """指定座標・期間の条件データを返す。

        入力違反は ``ConditionsQueryError``（地点解決・キャッシュ参照・外部呼び出しの前に判定）。
        外部ソースの失敗では例外を投げず、ソース状態に反映した結果を返す。
        時計はここで 1 回だけ読み、以降の判定にはその時刻を使う。
        """
        now = self._now()
        query = self.validate_query(
            lat=lat,
            lon=lon,
            start_date=start_date,
            end_date=end_date,
            tide_station_code=tide_station_code,
            now=now,
        )
        resolution = self._stations.resolve(query.lat, query.lon, query.tide_station_code)
        dates = _dates_between(query.start_date, query.end_date)
        station_code = resolution.station.code if resolution.station is not None else None

        forecast, marine, jma = await self._load_all(query, now, dates, station_code)

        tide = resolve_tide(
            dates, resolution.station, resolution.no_station_reason, jma, marine.value
        )
        return assemble(query, dates, now, forecast, marine, tide, self._settings)

    async def _load_all(
        self,
        query: ConditionsQuery,
        now: datetime,
        dates: Sequence[date],
        station_code: str | None,
    ) -> tuple[SourceLoad[ForecastSeries], SourceLoad[MarineSeries], JmaTideLoad | None]:
        """Forecast・Marine・潮位表を同じタスクグループで並行ロードする。

        各ロードは取得・形式の失敗を ``SourceLoad`` / ``JmaTideLoad`` に変換して例外を出さないため、
        1 ソースの失敗は他のソースに波及しない（要件 8.2）。``station_code`` が None なら
        潮位表はロードせず ``None`` を返す。
        """
        window = FetchWindow.for_today(now.date())
        forecast_results: list[SourceLoad[ForecastSeries]] = []
        marine_results: list[SourceLoad[MarineSeries]] = []
        tide_results: list[JmaTideLoad] = []

        async def run_forecast() -> None:
            forecast_results.append(
                await self._load_open_meteo(
                    SourceKind.FORECAST,
                    self._open_meteo.fetch_forecast,
                    parse_forecast,
                    query,
                    window,
                    now,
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
                    now,
                )
            )

        async def run_tide(code: str) -> None:
            tide_results.append(await self._load_tide(code, dates, query, now))

        async with anyio.create_task_group() as tg:
            tg.start_soon(run_forecast)
            tg.start_soon(run_marine)
            if station_code is not None:
                tg.start_soon(run_tide, station_code)

        return forecast_results[0], marine_results[0], (tide_results[0] if tide_results else None)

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

        started = time.perf_counter()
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
            self._log_call(source, query, started, failure, failed=True)
        except SourceFormatError:
            failure = INVALID_FORMAT_MESSAGE
            self._log_call(source, query, started, failure, failed=True)
        else:
            self._log_call(source, query, started, "ok")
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

    # ------------------------------------------------------------------
    # 潮位表ロード（気象庁）
    # ------------------------------------------------------------------

    async def _load_tide(
        self, station_code: str, dates: Sequence[date], query: ConditionsQuery, now: datetime
    ) -> JmaTideLoad:
        """要求期間に含まれる年（1〜2 年）ごとに潮位表をロードし、日付 → 1 日分にまとめる。

        ``failure`` は年の昇順で最初に失敗した年ファイルの理由。
        """
        days: dict[date, JmaTideDay] = {}
        failure: TideFallbackReason | None = None
        for year in sorted({d.year for d in dates}):
            year_days, year_failure = await self._load_tide_year(station_code, year, query, now)
            days.update(year_days)
            if failure is None:
                failure = year_failure
        return JmaTideLoad(days=days, failure=failure)

    async def _load_tide_year(
        self, station_code: str, year: int, query: ConditionsQuery, now: datetime
    ) -> tuple[dict[date, JmaTideDay], TideFallbackReason | None]:
        """1 地点・1 年の潮位表をキャッシュ方針に従ってロードする（要件 4.4, 7.4, 7.5）。

        - ``ok`` の保存は期限なしで再利用する（本文がパースできない保存は使わず再取得する）
        - ``not_found`` の保存が有効（``tide_not_found_ttl_hours`` 未満）なら外部を呼ばず未掲載
        - それ以外は取得し、404 は ``not_found``、パースできた本文は ``ok`` として保存する。
          取得失敗・形式不正は保存しない
        """
        not_found_ttl = timedelta(hours=self._settings.tide_not_found_ttl_hours)
        entry = await anyio.to_thread.run_sync(self._cache.get_tide_table, station_code, year)
        if entry is not None:
            if entry.status == "ok" and entry.body is not None:
                try:
                    return parse_jma_tide_text(entry.body, station_code), None
                except SourceFormatError:
                    pass  # 壊れた保存は使わない（再取得へ）
            elif tide_not_found_active(entry, now, not_found_ttl):
                return {}, TideFallbackReason.STATION_NOT_PUBLISHED

        detail = f" station={station_code} year={year}"
        started = time.perf_counter()
        try:
            body = await self._jma.fetch_year(station_code, year)
        except SourceFetchError as exc:
            self._log_call(SourceKind.TIDE, query, started, str(exc), detail, failed=True)
            return {}, TideFallbackReason.FETCH_FAILED

        if body is None:
            self._log_call(SourceKind.TIDE, query, started, "not_found (404)", detail, failed=True)
            await anyio.to_thread.run_sync(
                self._cache.put_tide_table,
                TideTableCacheEntry(
                    station_code=station_code,
                    year=year,
                    status="not_found",
                    fetched_at=now,
                    body=None,
                ),
            )
            return {}, TideFallbackReason.STATION_NOT_PUBLISHED

        try:
            days = parse_jma_tide_text(body, station_code)
        except SourceFormatError:
            self._log_call(
                SourceKind.TIDE, query, started, INVALID_FORMAT_MESSAGE, detail, failed=True
            )
            return {}, TideFallbackReason.INVALID_FORMAT

        self._log_call(SourceKind.TIDE, query, started, "ok", detail)
        await anyio.to_thread.run_sync(
            self._cache.put_tide_table,
            TideTableCacheEntry(
                station_code=station_code, year=year, status="ok", fetched_at=now, body=body
            ),
        )
        return days, None

    # ------------------------------------------------------------------
    # ログ
    # ------------------------------------------------------------------

    def _log_call(
        self,
        source: SourceKind,
        query: ConditionsQuery,
        started: float,
        outcome: str,
        detail: str = "",
        *,
        failed: bool = False,
    ) -> None:
        """外部呼び出し 1 回分を記録する（成功は INFO、失敗は WARNING）。座標は丸め値だけを出す。"""
        decimals = self._settings.cache_coord_decimals
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.log(
            logging.WARNING if failed else logging.INFO,
            "external call source=%s lat=%s lon=%s%s elapsed_ms=%.0f outcome=%s",
            source.value,
            round_coord(query.lat, decimals),
            round_coord(query.lon, decimals),
            detail,
            elapsed_ms,
            outcome,
        )


def _dates_between(start: date, end: date) -> list[date]:
    """``start``〜``end``（両端を含む）の日付を昇順で返す。"""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]
