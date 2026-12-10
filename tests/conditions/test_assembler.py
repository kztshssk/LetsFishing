"""ConditionsAssembler（assembler.py）の単体テスト。

要件 1.1, 1.2, 2.1, 3.1, 3.2, 3.3, 6.5, 8.1, 8.4, 9.1, 10.3。
"""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app.conditions.assembler import SourceLoad, assemble
from app.conditions.attribution import JMA_TIDE_ATTRIBUTION, OPEN_METEO_ATTRIBUTION
from app.conditions.domain.geo import haversine_km
from app.conditions.domain.sun import sun_times
from app.conditions.domain.tide import JmaTideLoad, TideResolution, resolve_tide
from app.conditions.domain.tide_phase import moon_age_at_jst_noon, tide_phase_for_moon_age
from app.conditions.models import (
    SCHEMA_VERSION,
    ConditionsQuery,
    MarineConditions,
    SourceKind,
    SourceState,
    StationSelection,
    TideDatum,
    TideFallbackReason,
    TideSource,
    TideStationRef,
)
from app.conditions.parsing.jma_tide import parse_jma_tide_text
from app.conditions.parsing.open_meteo import (
    ForecastSeries,
    MarineSeries,
    parse_forecast,
    parse_marine,
)
from app.conditions.settings import ConditionsSettings
from app.core.time import JST

LAT, LON = 35.62, 139.78
D1 = date(2026, 12, 10)
D2 = date(2026, 12, 11)
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=JST)
FETCHED = datetime(2026, 12, 10, 8, 30, tzinfo=JST)

STATION = TideStationRef(
    code="TK",
    name="東京",
    lat=35.65,
    lon=139.77,
    distance_km=3.4,
    selection=StationSelection.NEAREST,
)


def _query(start: date = D1, end: date = D2, code: str | None = None) -> ConditionsQuery:
    return ConditionsQuery(lat=LAT, lon=LON, start_date=start, end_date=end, tide_station_code=code)


def _settings() -> ConditionsSettings:
    return ConditionsSettings()


def _missing_load() -> SourceLoad:
    return SourceLoad(value=None, fetched_at=None, is_stale=False, message="timeout")


def _missing_tide(dates: list[date]) -> TideResolution:
    return resolve_tide(dates, None, TideFallbackReason.NO_STATION_IN_RANGE, None, None)


def _hours(day: date, count: int = 24) -> tuple[datetime, ...]:
    start = datetime(day.year, day.month, day.day, tzinfo=JST)
    return tuple(start + timedelta(hours=h) for h in range(count))


def _marine_at(grid_lat: float, grid_lon: float, times: tuple[datetime, ...]) -> MarineSeries:
    n = len(times)
    return MarineSeries(
        grid_lat=grid_lat,
        grid_lon=grid_lon,
        times=times,
        wave_height_m=(1.0,) * n,
        wave_direction_deg=(90.0,) * n,
        wave_period_s=(5.0,) * n,
        swell_wave_height_m=(0.5,) * n,
        swell_wave_direction_deg=(120.0,) * n,
        swell_wave_period_s=(8.0,) * n,
        sea_level_cm=tuple(float(i % 12) for i in range(n)),
    )


@pytest.fixture
def forecast_series(fixtures_dir: Path) -> ForecastSeries:
    return parse_forecast((fixtures_dir / "forecast_sample.json").read_text(encoding="utf-8"))


@pytest.fixture
def marine_series(fixtures_dir: Path) -> MarineSeries:
    return parse_marine((fixtures_dir / "marine_sample.json").read_text(encoding="utf-8"))


def _all_missing(dates: list[date]) -> MarineConditions:
    return assemble(
        _query(dates[0], dates[-1]),
        dates,
        NOW,
        _missing_load(),
        _missing_load(),
        _missing_tide(dates),
        _settings(),
    )


# --- 行数・日数・時刻（1.1, 1.2） ------------------------------------------------


def test_two_days_yield_48_hourly_rows_and_2_daily_rows() -> None:
    result = _all_missing([D1, D2])

    assert len(result.hourly) == 48
    assert len(result.daily) == 2
    assert [d.date for d in result.daily] == [D1, D2]
    expected_times = list(_hours(D1)) + list(_hours(D2))
    assert [h.time for h in result.hourly] == expected_times


def test_all_times_are_asia_tokyo_aware() -> None:
    result = _all_missing([D1, D2])

    for h in result.hourly:
        assert h.time.utcoffset() == timedelta(hours=9)
    assert result.generated_at == NOW
    assert result.timezone == "Asia/Tokyo"
    dumped = result.model_dump(mode="json")
    assert dumped["hourly"][0]["time"] == "2026-12-10T00:00:00+09:00"


def test_hourly_rows_are_all_none_when_every_source_missing() -> None:
    result = _all_missing([D1])

    for h in result.hourly:
        values = h.model_dump(exclude={"time"})
        assert all(v is None for v in values.values())


# --- 系列の突き合わせ（2.1, 3.1, 1.2） ------------------------------------------


def test_forecast_and_marine_values_matched_by_time_and_absent_hours_are_none(
    forecast_series: ForecastSeries, marine_series: MarineSeries
) -> None:
    dates = [D1]
    tide = resolve_tide(dates, STATION, None, JmaTideLoad(days={}, failure=None), marine_series)
    result = assemble(
        _query(D1, D1),
        dates,
        NOW,
        SourceLoad(value=forecast_series, fetched_at=FETCHED, is_stale=False, message=None),
        SourceLoad(value=marine_series, fetched_at=FETCHED, is_stale=False, message=None),
        tide,
        _settings(),
    )

    assert len(result.hourly) == 24
    for i, t in enumerate(forecast_series.times):
        row = result.hourly[t.hour]
        assert row.time == t
        assert row.wind_speed_ms == forecast_series.wind_speed_ms[i]
        assert row.wind_direction_deg == forecast_series.wind_direction_deg[i]
        assert row.wind_gust_ms == forecast_series.wind_gust_ms[i]
        assert row.precipitation_mm == forecast_series.precipitation_mm[i]
        assert row.weather_code == forecast_series.weather_code[i]
    for i, t in enumerate(marine_series.times):
        row = result.hourly[t.hour]
        assert row.wave_height_m == marine_series.wave_height_m[i]
        assert row.wave_direction_deg == marine_series.wave_direction_deg[i]
        assert row.wave_period_s == marine_series.wave_period_s[i]
        assert row.swell_wave_height_m == marine_series.swell_wave_height_m[i]
        assert row.swell_wave_direction_deg == marine_series.swell_wave_direction_deg[i]
        assert row.swell_wave_period_s == marine_series.swell_wave_period_s[i]
        assert row.tide_cm == marine_series.sea_level_cm[i]

    # フィクスチャの null は None のまま（0 や番兵値にならない）
    nulls_in_forecast = [
        v
        for series in (
            forecast_series.wind_speed_ms,
            forecast_series.wind_direction_deg,
            forecast_series.wind_gust_ms,
            forecast_series.precipitation_mm,
            forecast_series.weather_code,
        )
        for v in series
        if v is None
    ]
    assert nulls_in_forecast, "fixture should contain nulls"

    # 系列にない時刻（6〜23 時）はすべて None
    covered = {t.hour for t in forecast_series.times} | {t.hour for t in marine_series.times}
    for row in result.hourly:
        if row.time.hour not in covered:
            assert row.wind_speed_ms is None
            assert row.wave_height_m is None
            assert row.tide_cm is None
            assert row.weather_code is None


def test_series_matching_ignores_timezone_representation() -> None:
    """系列の時刻が UTC 表現でも同じ瞬間なら突き合わせる。"""
    utc_times = tuple(t.astimezone(UTC) for t in _hours(D1))
    forecast = ForecastSeries(
        times=utc_times,
        wind_speed_ms=tuple(float(h) for h in range(24)),
        wind_direction_deg=(0.0,) * 24,
        wind_gust_ms=(None,) * 24,
        precipitation_mm=(0.0,) * 24,
        weather_code=(3,) * 24,
    )
    result = assemble(
        _query(D1, D1),
        [D1],
        NOW,
        SourceLoad(value=forecast, fetched_at=FETCHED, is_stale=False, message=None),
        _missing_load(),
        _missing_tide([D1]),
        _settings(),
    )
    assert [h.wind_speed_ms for h in result.hourly] == [float(h) for h in range(24)]
    assert all(h.wind_gust_ms is None for h in result.hourly)
    assert all(h.weather_code == 3 for h in result.hourly)


def test_values_outside_requested_period_are_not_included() -> None:
    """取得窓（4 日分）の系列から要求日の行だけを作る。"""
    window = tuple(datetime(2026, 12, 10, tzinfo=JST) + timedelta(hours=h) for h in range(96))
    marine = _marine_at(35.62, 139.78, window)
    result = assemble(
        _query(D2, D2),
        [D2],
        NOW,
        _missing_load(),
        SourceLoad(value=marine, fetched_at=FETCHED, is_stale=False, message=None),
        _missing_tide([D2]),
        _settings(),
    )
    assert len(result.hourly) == 24
    assert result.hourly[0].time == datetime(2026, 12, 11, 0, tzinfo=JST)
    assert all(h.wave_height_m == 1.0 for h in result.hourly)


# --- 日別（6.5, 1.1） -------------------------------------------------------------


def test_daily_sun_moon_and_phase_present_even_when_all_sources_missing() -> None:
    result = _all_missing([D1, D2])

    for daily in result.daily:
        sunrise, sunset = sun_times(LAT, LON, daily.date)
        assert daily.sunrise == sunrise is not None
        assert daily.sunset == sunset is not None
        age = moon_age_at_jst_noon(daily.date)
        assert daily.moon_age_days == round(age, 1)
        assert daily.tide_phase == tide_phase_for_moon_age(age)
        assert daily.high_tides == []
        assert daily.low_tides == []


def test_daily_tide_extremes_from_jma(fixtures_dir: Path) -> None:
    text = (fixtures_dir / "jma_tide_sample.txt").read_text(encoding="utf-8")
    days = parse_jma_tide_text(text, "TK")
    dates = [date(2025, 12, 31), date(2026, 1, 1)]
    tide = resolve_tide(dates, STATION, None, JmaTideLoad(days=days, failure=None), None)
    result = assemble(
        _query(dates[0], dates[-1]),
        dates,
        datetime(2025, 12, 31, 6, tzinfo=JST),
        _missing_load(),
        _missing_load(),
        tide,
        _settings(),
    )

    for daily in result.daily:
        jma_day = days[daily.date]
        assert [(e.time, e.tide_cm) for e in daily.high_tides] == list(jma_day.highs)
        assert [(e.time, e.tide_cm) for e in daily.low_tides] == list(jma_day.lows)
        assert all(not e.estimated for e in daily.high_tides + daily.low_tides)
    for row in result.hourly:
        d = row.time.date()
        assert row.tide_cm == jma_day_value(days, d, row.time.hour)

    assert result.tide.source == TideSource.JMA
    assert result.tide.datum == TideDatum.JMA_TIDE_TABLE_DATUM
    assert result.tide.datum_label_ja == "潮位表基準面"
    assert result.tide.station == STATION
    tide_status = result.sources[2]
    assert tide_status.source == SourceKind.TIDE
    assert tide_status.state == SourceState.OK
    assert result.attributions == [JMA_TIDE_ATTRIBUTION]


def jma_day_value(days: dict, d: date, hour: int) -> float | None:
    value = days[d].hourly_cm[hour]
    return None if value is None else float(value)


# --- 格子点（3.2, 3.3） ----------------------------------------------------------


def _grid_result(grid_lat: float, grid_lon: float) -> MarineConditions:
    marine = _marine_at(grid_lat, grid_lon, _hours(D1))
    return assemble(
        _query(D1, D1),
        [D1],
        NOW,
        _missing_load(),
        SourceLoad(value=marine, fetched_at=FETCHED, is_stale=False, message=None),
        _missing_tide([D1]),
        _settings(),
    )


def test_marine_grid_6km_away_is_flagged_far() -> None:
    grid_lat = LAT + 6.0 / 111.195  # 北へ約 6 km
    result = _grid_result(grid_lat, LON)

    grid = result.marine_grid
    assert grid is not None
    assert grid.lat == grid_lat
    assert grid.lon == LON
    assert grid.distance_km == pytest.approx(haversine_km(LAT, LON, grid_lat, LON))
    assert grid.distance_km == pytest.approx(6.0, abs=0.01)
    assert grid.is_far is True
    assert grid.far_threshold_km == 5.0


def test_marine_grid_near_is_not_far_and_threshold_boundary_is_far() -> None:
    near = _grid_result(LAT + 1.0 / 111.195, LON).marine_grid
    assert near is not None
    assert near.is_far is False

    grid_lat = LAT + 2.0 / 111.195
    marine = _marine_at(grid_lat, LON, _hours(D1))
    exact = haversine_km(LAT, LON, grid_lat, LON)
    settings = ConditionsSettings(far_grid_threshold_km=exact)
    result = assemble(
        _query(D1, D1),
        [D1],
        NOW,
        _missing_load(),
        SourceLoad(value=marine, fetched_at=FETCHED, is_stale=False, message=None),
        _missing_tide([D1]),
        settings,
    )
    assert result.marine_grid is not None
    assert result.marine_grid.is_far is True  # distance >= threshold
    assert result.marine_grid.far_threshold_km == exact


def test_marine_grid_from_fixture(marine_series: MarineSeries) -> None:
    result = assemble(
        _query(D1, D1),
        [D1],
        NOW,
        _missing_load(),
        SourceLoad(value=marine_series, fetched_at=FETCHED, is_stale=False, message=None),
        _missing_tide([D1]),
        _settings(),
    )
    grid = result.marine_grid
    assert grid is not None
    assert (grid.lat, grid.lon) == (marine_series.grid_lat, marine_series.grid_lon)
    assert grid.distance_km == pytest.approx(
        haversine_km(LAT, LON, marine_series.grid_lat, marine_series.grid_lon)
    )
    assert grid.is_far is (grid.distance_km >= 5.0)


def test_marine_grid_is_none_when_marine_missing() -> None:
    assert _all_missing([D1]).marine_grid is None


# --- ソース状態（8.1, 8.4） ------------------------------------------------------


def test_all_sources_missing_status() -> None:
    result = _all_missing([D1, D2])

    assert [s.source for s in result.sources] == [
        SourceKind.FORECAST,
        SourceKind.MARINE,
        SourceKind.TIDE,
    ]
    assert all(s.state == SourceState.MISSING for s in result.sources)
    assert all(s.fetched_at is None for s in result.sources)
    assert all(s.is_stale is False for s in result.sources)
    assert result.sources[0].message == "timeout"
    assert result.sources[2].message is not None
    assert result.tide.source is None
    assert result.tide.datum is None
    assert result.attributions == []


def test_status_carries_fetched_at_stale_and_message(
    forecast_series: ForecastSeries, marine_series: MarineSeries
) -> None:
    stale_at = datetime(2026, 12, 9, 23, 0, tzinfo=JST)
    tide = resolve_tide([D1], STATION, None, JmaTideLoad(days={}, failure=None), marine_series)
    result = assemble(
        _query(D1, D1),
        [D1],
        NOW,
        SourceLoad(value=forecast_series, fetched_at=stale_at, is_stale=True, message="timeout"),
        SourceLoad(value=marine_series, fetched_at=FETCHED, is_stale=False, message=None),
        tide,
        _settings(),
    )
    forecast_status, marine_status, tide_status = result.sources
    assert forecast_status.state == SourceState.OK
    assert forecast_status.fetched_at == stale_at
    assert forecast_status.is_stale is True
    assert forecast_status.message == "timeout"
    assert marine_status.state == SourceState.OK
    assert marine_status.fetched_at == FETCHED
    assert marine_status.is_stale is False
    assert marine_status.message is None
    assert tide_status.state == SourceState.FALLBACK
    assert tide_status.message == tide.message
    # フォールバック潮位は海洋予報の値なので、その取得時刻・古さを引き継ぐ
    assert tide_status.fetched_at == FETCHED
    assert tide_status.is_stale is False

    assert result.tide.source == TideSource.OPEN_METEO
    assert result.tide.datum == TideDatum.MSL
    assert result.tide.datum_label_ja == "平均海面"
    assert result.tide.fallback_reason == TideFallbackReason.DATES_NOT_COVERED
    assert result.attributions == [OPEN_METEO_ATTRIBUTION]


def test_missing_source_ignores_fetched_at_from_load() -> None:
    """値のないロードは MISSING（取得時刻・古さは値がある場合だけ意味を持つ）。"""
    load = SourceLoad(value=None, fetched_at=FETCHED, is_stale=True, message="invalid format")
    result = assemble(_query(D1, D1), [D1], NOW, load, load, _missing_tide([D1]), _settings())
    assert result.sources[0].state == SourceState.MISSING
    assert result.sources[0].fetched_at is None
    assert result.sources[0].is_stale is False
    assert result.sources[0].message == "invalid format"


# --- 出典（9.1） -----------------------------------------------------------------


def test_attributions_open_meteo_only_when_forecast_used() -> None:
    forecast = ForecastSeries(
        times=_hours(D1),
        wind_speed_ms=(1.0,) * 24,
        wind_direction_deg=(0.0,) * 24,
        wind_gust_ms=(2.0,) * 24,
        precipitation_mm=(0.0,) * 24,
        weather_code=(0,) * 24,
    )
    result = assemble(
        _query(D1, D1),
        [D1],
        NOW,
        SourceLoad(value=forecast, fetched_at=FETCHED, is_stale=True, message=None),
        _missing_load(),
        _missing_tide([D1]),
        _settings(),
    )
    assert result.attributions == [OPEN_METEO_ATTRIBUTION]


def test_attributions_both_when_open_meteo_and_jma_used(
    fixtures_dir: Path, marine_series: MarineSeries
) -> None:
    days = parse_jma_tide_text(
        (fixtures_dir / "jma_tide_sample.txt").read_text(encoding="utf-8"), "TK"
    )
    dates = [date(2026, 1, 1)]
    tide = resolve_tide(dates, STATION, None, JmaTideLoad(days=days, failure=None), None)
    result = assemble(
        _query(dates[0], dates[0]),
        dates,
        NOW,
        _missing_load(),
        SourceLoad(value=marine_series, fetched_at=FETCHED, is_stale=False, message=None),
        tide,
        _settings(),
    )
    assert result.attributions == [OPEN_METEO_ATTRIBUTION, JMA_TIDE_ATTRIBUTION]


# --- エコーと版（10.3, 10.1） ----------------------------------------------------


def test_query_echo_and_schema_version() -> None:
    query = ConditionsQuery(lat=LAT, lon=LON, start_date=D1, end_date=D2, tide_station_code="TK")
    result = assemble(
        query,
        [D1, D2],
        NOW,
        _missing_load(),
        _missing_load(),
        _missing_tide([D1, D2]),
        _settings(),
    )
    assert result.query == query
    assert result.schema_version == SCHEMA_VERSION == "1.0"


def test_daily_and_hourly_sorted_even_if_dates_unsorted_or_duplicated() -> None:
    result = assemble(
        _query(D1, D2),
        [D2, D1, D2],
        NOW,
        _missing_load(),
        _missing_load(),
        _missing_tide([D1, D2]),
        _settings(),
    )
    assert [d.date for d in result.daily] == [D1, D2]
    assert len(result.hourly) == 48
    assert result.hourly == sorted(result.hourly, key=lambda h: h.time)
