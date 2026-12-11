"""各ソースのロード結果と算出値から ``MarineConditions`` を組み立てる（ConditionsAssembler）。

I/O と時計の読み取りを持たない純粋関数。現在時刻（``generated_at``）は呼び出し側が渡す。

- 期間の各日 0〜23 時（Asia/Tokyo）の行を作り、気象・波・潮位の系列を時刻で突き合わせる。
  系列にない時刻の値は ``None``（要件 1.1, 1.2, 2.1, 3.1）
- 日別の日の出・日の入り・月齢（小数第 1 位に丸め）・潮回りは外部ソースの成否に関係なく
  必ず算出する。満干は ``TideResolution`` から詰める（要件 6.5, 8.4）
- 海洋予報の格子点は要求座標（丸め前）からの距離と遠方フラグ（距離 >= 警告距離）を持つ
  （要件 3.2, 3.3）
- ソース状態は FORECAST / MARINE / TIDE の順に常に 3 件（要件 8.1）
- 出典は値の作成に使ったソースだけ（要件 9.1）。Forecast / Marine のどちらかに値がある、
  または潮汐がフォールバックなら Open-Meteo、潮汐が気象庁なら気象庁
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.conditions.attribution import AttributionProvider, attributions_for
from app.conditions.domain.geo import haversine_km
from app.conditions.domain.sun import sun_times
from app.conditions.domain.tide import TideResolution
from app.conditions.domain.tide_phase import moon_age_at_jst_noon, tide_phase_for_moon_age
from app.conditions.models import (
    SCHEMA_VERSION,
    TIMEZONE_NAME,
    ConditionsQuery,
    DailyConditions,
    HourlyConditions,
    MarineConditions,
    MarineGridPoint,
    SourceKind,
    SourceState,
    SourceStatus,
    TideSource,
)
from app.conditions.parsing.open_meteo import ForecastSeries, MarineSeries
from app.conditions.settings import ConditionsSettings
from app.core.time import JST

_HOURS_PER_DAY = 24
_MOON_AGE_DECIMALS = 1


@dataclass(frozen=True)
class SourceLoad[T]:
    """1 ソース（Forecast / Marine）のロード結果。"""

    value: T | None  # パース済み系列。欠損時 None
    fetched_at: datetime | None  # 外部から取得した時刻
    is_stale: bool  # TTL 切れ（許容期間内）の保存値を使った
    message: str | None  # 失敗理由などの短文


def assemble(
    query: ConditionsQuery,
    dates: Sequence[date],
    now: datetime,
    forecast: SourceLoad[ForecastSeries],
    marine: SourceLoad[MarineSeries],
    tide: TideResolution,
    settings: ConditionsSettings,
) -> MarineConditions:
    """ロード結果と算出値から結果全体を組み立てる。"""
    days = sorted(set(dates))
    forecast_series = forecast.value
    marine_series = marine.value

    forecast_index = _index_by_time(forecast_series.times) if forecast_series else {}
    marine_index = _index_by_time(marine_series.times) if marine_series else {}
    tide_by_time = {_time_key(t): v for t, v in tide.hourly_cm.items()}

    hourly: list[HourlyConditions] = []
    for day in days:
        midnight = datetime(day.year, day.month, day.day, tzinfo=JST)
        for hour in range(_HOURS_PER_DAY):
            time = midnight + timedelta(hours=hour)
            key = _time_key(time)
            fi = forecast_index.get(key)
            mi = marine_index.get(key)
            hourly.append(
                HourlyConditions(
                    time=time,
                    wind_speed_ms=_pick(forecast_series, "wind_speed_ms", fi),
                    wind_direction_deg=_pick(forecast_series, "wind_direction_deg", fi),
                    wind_gust_ms=_pick(forecast_series, "wind_gust_ms", fi),
                    precipitation_mm=_pick(forecast_series, "precipitation_mm", fi),
                    weather_code=_pick_weather_code(forecast_series, fi),
                    wave_height_m=_pick(marine_series, "wave_height_m", mi),
                    wave_direction_deg=_pick(marine_series, "wave_direction_deg", mi),
                    wave_period_s=_pick(marine_series, "wave_period_s", mi),
                    swell_wave_height_m=_pick(marine_series, "swell_wave_height_m", mi),
                    swell_wave_direction_deg=_pick(marine_series, "swell_wave_direction_deg", mi),
                    swell_wave_period_s=_pick(marine_series, "swell_wave_period_s", mi),
                    tide_cm=tide_by_time.get(key),
                )
            )

    daily: list[DailyConditions] = []
    for day in days:
        sunrise, sunset = sun_times(query.lat, query.lon, day)
        moon_age = moon_age_at_jst_noon(day)
        daily.append(
            DailyConditions(
                date=day,
                sunrise=sunrise,
                sunset=sunset,
                moon_age_days=round(moon_age, _MOON_AGE_DECIMALS),
                tide_phase=tide_phase_for_moon_age(moon_age),
                high_tides=list(tide.highs.get(day, [])),
                low_tides=list(tide.lows.get(day, [])),
            )
        )

    marine_grid: MarineGridPoint | None = None
    if marine_series is not None:
        distance_km = haversine_km(
            query.lat, query.lon, marine_series.grid_lat, marine_series.grid_lon
        )
        threshold = settings.far_grid_threshold_km
        marine_grid = MarineGridPoint(
            lat=marine_series.grid_lat,
            lon=marine_series.grid_lon,
            distance_km=distance_km,
            is_far=distance_km >= threshold,
            far_threshold_km=threshold,
        )

    sources = [
        _load_status(SourceKind.FORECAST, forecast),
        _load_status(SourceKind.MARINE, marine),
        _tide_status(tide, marine),
    ]

    used: set[AttributionProvider] = set()
    if forecast_series is not None or marine_series is not None:
        used.add("open_meteo")
    if tide.info.source == TideSource.OPEN_METEO:
        used.add("open_meteo")
    elif tide.info.source == TideSource.JMA:
        used.add("jma")

    return MarineConditions(
        schema_version=SCHEMA_VERSION,
        query=query,
        generated_at=now,
        timezone=TIMEZONE_NAME,
        hourly=hourly,
        daily=daily,
        marine_grid=marine_grid,
        tide=tide.info,
        sources=sources,
        attributions=attributions_for(used),
    )


def _time_key(value: datetime) -> datetime:
    """突き合わせ用のキー（同じ瞬間なら表現のタイムゾーンによらず一致させる）。"""
    return value.astimezone(JST)


def _index_by_time(times: Sequence[datetime]) -> dict[datetime, int]:
    return {_time_key(t): i for i, t in enumerate(times)}


def _pick(
    series: ForecastSeries | MarineSeries | None, field: str, index: int | None
) -> float | int | None:
    if series is None or index is None:
        return None
    return getattr(series, field)[index]


def _pick_weather_code(series: ForecastSeries | None, index: int | None) -> int | None:
    if series is None or index is None:
        return None
    return series.weather_code[index]


def _load_status(kind: SourceKind, load: SourceLoad) -> SourceStatus:
    if load.value is None:
        return SourceStatus(
            source=kind,
            state=SourceState.MISSING,
            fetched_at=None,
            is_stale=False,
            message=load.message,
        )
    return SourceStatus(
        source=kind,
        state=SourceState.OK,
        fetched_at=load.fetched_at,
        is_stale=load.is_stale,
        message=load.message,
    )


def _tide_status(tide: TideResolution, marine: SourceLoad[MarineSeries]) -> SourceStatus:
    # フォールバック潮位は海洋予報の海面高度なので、その取得時刻・古さを引き継ぐ。
    # 気象庁の潮位表の取得時刻は TideResolution に含まれないため None とする。
    if tide.state == SourceState.FALLBACK:
        fetched_at, is_stale = marine.fetched_at, marine.is_stale
    else:
        fetched_at, is_stale = None, False
    return SourceStatus(
        source=SourceKind.TIDE,
        state=tide.state,
        fetched_at=fetched_at,
        is_stale=is_stale,
        message=tide.message,
    )
