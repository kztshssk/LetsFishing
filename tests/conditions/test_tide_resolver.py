"""TideResolver（domain/tide.py）の単体テスト（要件 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5）。"""

import math
from datetime import date, datetime, timedelta

import pytest

from app.conditions.domain.tide import (
    JmaTideLoad,
    TideResolution,
    estimate_extremes,
    resolve_tide,
)
from app.conditions.models import (
    TIDE_DATUM_LABELS_JA,
    SourceState,
    StationSelection,
    TideDatum,
    TideFallbackReason,
    TideSource,
    TideStationRef,
)
from app.conditions.parsing.jma_tide import JmaTideDay
from app.conditions.parsing.open_meteo import MarineSeries
from app.core.time import JST

D1 = date(2026, 12, 10)
D2 = date(2026, 12, 11)
WINDOW_START = datetime(2026, 12, 10, 0, tzinfo=JST)  # 取得窓: 今日〜3 日後（4 日分）
WINDOW_HOURS = 96

STATION = TideStationRef(
    code="TK",
    name="東京",
    lat=35.65,
    lon=139.77,
    distance_km=2.1,
    selection=StationSelection.NEAREST,
)


def _jma_day(day: date, base: int = 100) -> JmaTideDay:
    hourly = tuple(base + h for h in range(24))
    return JmaTideDay(
        day=day,
        station_code="TK",
        hourly_cm=hourly,
        highs=(
            (datetime(day.year, day.month, day.day, 4, 8, tzinfo=JST), 180),
            (datetime(day.year, day.month, day.day, 16, 30, tzinfo=JST), 170),
        ),
        lows=((datetime(day.year, day.month, day.day, 10, 15, tzinfo=JST), 20),),
    )


def _marine(
    values: list[float | None] | None = None, start: datetime = WINDOW_START
) -> MarineSeries:
    if values is None:
        # 半日周期（12 時間）の正弦波。極大は 3, 15 時、極小は 9, 21 時
        values = [round(50 * math.sin(2 * math.pi * (h - 0) / 12), 1) for h in range(WINDOW_HOURS)]
    n = len(values)
    times = tuple(start + timedelta(hours=i) for i in range(n))
    nones: tuple[float | None, ...] = (None,) * n
    return MarineSeries(
        grid_lat=35.6,
        grid_lon=139.8,
        times=times,
        wave_height_m=nones,
        wave_direction_deg=nones,
        wave_period_s=nones,
        swell_wave_height_m=nones,
        swell_wave_direction_deg=nones,
        swell_wave_period_s=nones,
        sea_level_cm=tuple(values),
    )


def _hours(day: date) -> list[datetime]:
    return [datetime(day.year, day.month, day.day, h, tzinfo=JST) for h in range(24)]


# --- estimate_extremes ------------------------------------------------------------


def _t(i: int) -> datetime:
    return WINDOW_START + timedelta(hours=i)


def test_estimate_extremes_finds_local_maxima_and_minima() -> None:
    values = [0.0, 10.0, 20.0, 10.0, 0.0, -10.0, 0.0, 5.0]
    times = [_t(i) for i in range(len(values))]
    highs, lows = estimate_extremes(times, values)
    assert [(e.time, e.tide_cm) for e in highs] == [(_t(2), 20.0)]
    assert [(e.time, e.tide_cm) for e in lows] == [(_t(5), -10.0)]
    assert all(e.estimated for e in highs + lows)


def test_estimate_extremes_plateau_takes_first_point() -> None:
    # v[i-1] < v[i] >= v[i+1] → 平坦な頂上は最初の点、谷も同様
    values = [0.0, 30.0, 30.0, 0.0, -20.0, -20.0, 5.0]
    times = [_t(i) for i in range(len(values))]
    highs, lows = estimate_extremes(times, values)
    assert [e.time for e in highs] == [_t(1)]
    assert [e.time for e in lows] == [_t(4)]


def test_estimate_extremes_ignores_edges_and_points_next_to_none() -> None:
    # 端点（i=0, n-1）は対象外。None を挟む点（i=2 の隣が None）も対象外
    values: list[float | None] = [50.0, 10.0, 40.0, None, 30.0, 0.0, 20.0, 60.0]
    times = [_t(i) for i in range(len(values))]
    highs, lows = estimate_extremes(times, values)
    assert highs == []
    assert [e.time for e in lows] == [_t(1), _t(5)]


def test_estimate_extremes_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError):
        estimate_extremes([_t(0), _t(1)], [1.0])


# --- resolve_tide: 気象庁 ---------------------------------------------------------


def test_all_dates_covered_uses_jma() -> None:
    jma = JmaTideLoad(days={D1: _jma_day(D1), D2: _jma_day(D2, base=200)}, failure=None)
    res = resolve_tide([D1, D2], STATION, None, jma, _marine())

    assert isinstance(res, TideResolution)
    assert res.state is SourceState.OK
    assert res.message is None
    assert res.info.source is TideSource.JMA
    assert res.info.datum is TideDatum.JMA_TIDE_TABLE_DATUM
    assert res.info.datum_label_ja == "潮位表基準面"
    assert res.info.station == STATION
    assert res.info.fallback_reason is None

    # 時間別潮位は気象庁の値のみ（海面高度と混在しない）
    assert set(res.hourly_cm) == set(_hours(D1) + _hours(D2))
    assert res.hourly_cm[datetime(2026, 12, 10, 5, tzinfo=JST)] == 105
    assert res.hourly_cm[datetime(2026, 12, 11, 23, tzinfo=JST)] == 223

    # 満干は気象庁の値そのまま、推定フラグなし
    assert [(e.time, e.tide_cm) for e in res.highs[D1]] == [
        (datetime(2026, 12, 10, 4, 8, tzinfo=JST), 180),
        (datetime(2026, 12, 10, 16, 30, tzinfo=JST), 170),
    ]
    assert [(e.time, e.tide_cm) for e in res.lows[D2]] == [
        (datetime(2026, 12, 11, 10, 15, tzinfo=JST), 20),
    ]
    assert all(not e.estimated for d in (D1, D2) for e in res.highs[d] + res.lows[d])


def test_jma_hourly_none_is_omitted() -> None:
    day = _jma_day(D1)
    hourly = list(day.hourly_cm)
    hourly[3] = None
    day = JmaTideDay(day=D1, station_code="TK", hourly_cm=tuple(hourly), highs=day.highs, lows=())
    res = resolve_tide([D1], STATION, None, JmaTideLoad(days={D1: day}, failure=None), None)
    assert res.info.source is TideSource.JMA
    assert datetime(2026, 12, 10, 3, tzinfo=JST) not in res.hourly_cm
    assert len(res.hourly_cm) == 23
    assert res.lows[D1] == []


def test_extra_jma_days_outside_request_are_not_returned() -> None:
    jma = JmaTideLoad(days={D1: _jma_day(D1), D2: _jma_day(D2)}, failure=None)
    res = resolve_tide([D1], STATION, None, jma, None)
    assert set(res.hourly_cm) == set(_hours(D1))
    assert set(res.highs) == {D1}
    assert set(res.lows) == {D1}


# --- resolve_tide: フォールバック -------------------------------------------------


def test_one_missing_day_switches_whole_period_to_marine() -> None:
    jma = JmaTideLoad(days={D1: _jma_day(D1)}, failure=None)  # D2 が欠ける
    marine = _marine()
    res = resolve_tide([D1, D2], STATION, None, jma, marine)

    assert res.state is SourceState.FALLBACK
    assert res.info.source is TideSource.OPEN_METEO
    assert res.info.datum is TideDatum.MSL
    assert res.info.datum_label_ja == TIDE_DATUM_LABELS_JA[TideDatum.MSL] == "平均海面"
    assert res.info.fallback_reason is TideFallbackReason.DATES_NOT_COVERED
    assert res.info.station == STATION
    assert res.message

    # 期間全体が海面高度（D1 にも気象庁の値を使わない）
    expected = dict(zip(marine.times, marine.sea_level_cm, strict=True))
    assert set(res.hourly_cm) == set(_hours(D1) + _hours(D2))
    for t, v in res.hourly_cm.items():
        assert v == expected[t]
    jma_d1 = {h: v for h, v in zip(_hours(D1), _jma_day(D1).hourly_cm, strict=True)}
    assert any(res.hourly_cm[t] != jma_d1[t] for t in _hours(D1))

    # 満干は推定、気象庁の満干は含まない
    for d in (D1, D2):
        assert [e.time.hour for e in res.highs[d]] == [3, 15]
        assert [e.time.hour for e in res.lows[d]] == [9, 21]
        assert all(e.estimated for e in res.highs[d] + res.lows[d])
        assert all(e.time.date() == d for e in res.highs[d] + res.lows[d])


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (TideFallbackReason.STATION_NOT_PUBLISHED, TideFallbackReason.STATION_NOT_PUBLISHED),
        (TideFallbackReason.FETCH_FAILED, TideFallbackReason.FETCH_FAILED),
        (TideFallbackReason.INVALID_FORMAT, TideFallbackReason.INVALID_FORMAT),
        (None, TideFallbackReason.DATES_NOT_COVERED),
    ],
)
def test_fallback_reason_from_jma_load(
    failure: TideFallbackReason | None, expected: TideFallbackReason
) -> None:
    jma = JmaTideLoad(days={}, failure=failure)
    res = resolve_tide([D1], STATION, None, jma, _marine())
    assert res.info.source is TideSource.OPEN_METEO
    assert res.info.fallback_reason is expected


def test_failure_with_all_dates_parsed_still_uses_jma() -> None:
    # 年またぎで翌年分が失敗しても、要求日がすべて揃っていれば気象庁を使う
    jma = JmaTideLoad(days={D1: _jma_day(D1)}, failure=TideFallbackReason.FETCH_FAILED)
    res = resolve_tide([D1], STATION, None, jma, _marine())
    assert res.info.source is TideSource.JMA
    assert res.info.fallback_reason is None


def test_no_station_falls_back_with_no_station_reason() -> None:
    res = resolve_tide([D1], None, TideFallbackReason.NO_STATION_IN_RANGE, None, _marine())
    assert res.state is SourceState.FALLBACK
    assert res.info.source is TideSource.OPEN_METEO
    assert res.info.station is None
    assert res.info.fallback_reason is TideFallbackReason.NO_STATION_IN_RANGE


def test_fallback_estimates_use_whole_window_and_keep_only_requested_dates() -> None:
    # 要求日 D2 の 0 時が極小: 前日 23 時の値（窓内）があるので推定できる
    values: list[float | None] = [10.0] * WINDOW_HOURS
    idx_d2_0 = 24
    values[idx_d2_0 - 1] = 5.0
    values[idx_d2_0] = -30.0
    for i in range(idx_d2_0 + 1, WINDOW_HOURS):
        values[i] = float(i - idx_d2_0 - 1)  # 単調増加（以降に極値なし）
    values[5] = 99.0  # D1 の極大（要求外なので返らない）
    res = resolve_tide([D2], STATION, None, JmaTideLoad(days={}, failure=None), _marine(values))
    assert set(res.highs) == {D2}
    assert set(res.lows) == {D2}
    assert [(e.time, e.tide_cm) for e in res.lows[D2]] == [
        (datetime(2026, 12, 11, 0, tzinfo=JST), -30.0)
    ]
    assert res.highs[D2] == []
    assert set(res.hourly_cm) == set(_hours(D2))


def test_fallback_hourly_skips_none_values() -> None:
    values: list[float | None] = [float(i % 7) for i in range(WINDOW_HOURS)]
    values[2] = None
    res = resolve_tide([D1], STATION, None, JmaTideLoad(days={}, failure=None), _marine(values))
    assert res.info.source is TideSource.OPEN_METEO
    assert datetime(2026, 12, 10, 2, tzinfo=JST) not in res.hourly_cm
    assert len(res.hourly_cm) == 23


# --- resolve_tide: 欠損 -----------------------------------------------------------


@pytest.mark.parametrize(
    "marine",
    [None, _marine([None] * WINDOW_HOURS)],
    ids=["no-marine", "all-none-sea-level"],
)
def test_neither_source_is_missing(marine: MarineSeries | None) -> None:
    jma = JmaTideLoad(days={}, failure=TideFallbackReason.STATION_NOT_PUBLISHED)
    res = resolve_tide([D1, D2], STATION, None, jma, marine)
    assert res.state is SourceState.MISSING
    assert res.info.source is None
    assert res.info.datum is None
    assert res.info.datum_label_ja is None
    assert res.info.station == STATION
    assert res.info.fallback_reason is TideFallbackReason.STATION_NOT_PUBLISHED
    assert res.message
    assert dict(res.hourly_cm) == {}
    assert all(res.highs.get(d, []) == [] for d in (D1, D2))
    assert all(res.lows.get(d, []) == [] for d in (D1, D2))


def test_no_station_and_no_marine_is_missing() -> None:
    res = resolve_tide([D1], None, TideFallbackReason.NO_STATION_IN_RANGE, None, None)
    assert res.state is SourceState.MISSING
    assert res.info.source is None
    assert res.info.fallback_reason is TideFallbackReason.NO_STATION_IN_RANGE
