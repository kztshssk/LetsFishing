"""OpenMeteoParsers（parsing/open_meteo.py）の単体テスト。

対象要件: 1.2, 2.1, 2.3, 3.1, 3.2, 3.4, 5.1, 8.5。

フィクスチャは Open-Meteo の実際の応答（2026-12-10 取得、東京湾 35.62N 139.78E、
``timezone=Asia/Tokyo``、``start_date=2026-12-10``、``end_date=2026-12-11``）を、先頭 6 時間
（2026-12-10T00:00〜05:00）に切り詰め、2 スペースのインデントで整形したもの。
出典: Weather data by Open-Meteo.com（CC BY 4.0）。

- ``fixtures/forecast_sample.json``: Forecast API
  （``hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code``、
  ``wind_speed_unit=ms``）。応答の格子点は 35.6N 139.75E
- ``fixtures/marine_sample.json``: Marine API
  （``hourly=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,``
  ``swell_wave_period,sea_level_height_msl``）。実際に使われた格子点は 35.625N 139.87502E

切り詰め以外に手で変えた値（null の扱いを検証するため。実応答には null がなかった）:

- forecast: ``wind_gusts_10m[2]``（02:00、元 7.0）と ``weather_code[4]``（04:00、元 2）を null
- marine: ``swell_wave_height[1]``（01:00、元 0.08）と
  ``sea_level_height_msl[3]``（03:00、元 0.25）を null

形式不正のケースは、このフィクスチャを最小限変えた応答で作る。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.conditions.parsing.errors import SourceFormatError
from app.conditions.parsing.open_meteo import (
    ForecastSeries,
    MarineSeries,
    parse_forecast,
    parse_marine,
)
from app.core.time import JST

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _forecast() -> dict[str, Any]:
    return _load("forecast_sample.json")


def _marine() -> dict[str, Any]:
    return _load("marine_sample.json")


def _dump(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


EXPECTED_TIMES = tuple(datetime(2026, 12, 10, h, 0, tzinfo=JST) for h in range(6))


# ---------------------------------------------------------------------------
# parse_forecast
# ---------------------------------------------------------------------------


def test_parse_forecast_builds_series_from_fixture() -> None:
    series = parse_forecast((FIXTURES / "forecast_sample.json").read_text(encoding="utf-8"))

    assert isinstance(series, ForecastSeries)
    assert series.times == EXPECTED_TIMES
    assert series.wind_speed_ms == (3.44, 3.47, 3.24, 3.55, 3.62, 3.88)
    assert series.wind_direction_deg == (26.0, 12.0, 9.0, 10.0, 6.0, 12.0)
    assert series.wind_gust_ms == (7.3, 7.0, None, 7.1, 7.0, 7.3)
    assert series.precipitation_mm == (0.0, 0.1, 0.0, 0.0, 0.0, 0.0)
    assert series.weather_code == (3, 51, 3, 2, None, 2)


def test_parse_forecast_times_are_asia_tokyo_aware() -> None:
    series = parse_forecast(_dump(_forecast()))

    for t in series.times:
        assert t.tzinfo is not None
        assert t.utcoffset() is not None
        assert t.utcoffset().total_seconds() == 9 * 3600
    # 00:00 JST は前日 15:00 UTC
    assert series.times[0].isoformat() == "2026-12-10T00:00:00+09:00"


def test_parse_forecast_value_types() -> None:
    series = parse_forecast(_dump(_forecast()))

    # 整数で返ってくる風向も float に揃え、天気コードは int（bool ではない）
    assert all(type(v) is float for v in series.wind_direction_deg)
    assert all(v is None or type(v) is int for v in series.weather_code)


def test_parse_forecast_null_becomes_none_not_zero() -> None:
    series = parse_forecast(_dump(_forecast()))

    assert series.wind_gust_ms[2] is None
    assert series.weather_code[4] is None


def test_parse_forecast_accepts_integral_float_weather_code() -> None:
    data = _forecast()
    data["hourly"]["weather_code"][0] = 3.0

    assert parse_forecast(_dump(data)).weather_code[0] == 3


# ---------------------------------------------------------------------------
# parse_marine
# ---------------------------------------------------------------------------


def test_parse_marine_builds_series_and_grid_point_from_fixture() -> None:
    series = parse_marine((FIXTURES / "marine_sample.json").read_text(encoding="utf-8"))

    assert isinstance(series, MarineSeries)
    # 要求座標（35.62, 139.78）ではなく、応答が示す実際の格子点
    assert series.grid_lat == 35.625
    assert series.grid_lon == 139.87502
    assert series.times == EXPECTED_TIMES
    assert series.wave_height_m == (0.26, 0.24, 0.24, 0.22, 0.2, 0.2)
    assert series.wave_direction_deg == (30.0, 30.0, 29.0, 29.0, 29.0, 30.0)
    assert series.wave_period_s == (2.6, 2.6, 2.6, 2.6, 2.6, 2.6)
    assert series.swell_wave_height_m == (0.08, None, 0.1, 0.1, 0.08, 0.08)
    assert series.swell_wave_direction_deg == (184.0, 136.0, 88.0, 40.0, 39.0, 37.0)
    assert series.swell_wave_period_s == (5.1, 4.6, 3.85, 3.35, 3.25, 3.35)


def test_parse_marine_converts_sea_level_m_to_cm() -> None:
    series = parse_marine(_dump(_marine()))

    assert series.sea_level_cm[3] is None
    expected = (-66.0, -41.0, -9.0, None, 55.0, 73.0)
    for got, want in zip(series.sea_level_cm, expected, strict=True):
        if want is None:
            assert got is None
        else:
            assert got == pytest.approx(want)


def test_parse_marine_times_are_asia_tokyo_aware() -> None:
    series = parse_marine(_dump(_marine()))

    assert all(t.tzinfo is not None for t in series.times)
    assert series.times[-1].isoformat() == "2026-12-10T05:00:00+09:00"


# ---------------------------------------------------------------------------
# 形式不正（両パーサー共通）
# ---------------------------------------------------------------------------

_PARSERS = [
    pytest.param(parse_forecast, _forecast, "wind_speed_10m", id="forecast"),
    pytest.param(parse_marine, _marine, "wave_height", id="marine"),
]


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_different_utc_offset(parse: Any, load: Any, var: str) -> None:
    data = load()
    data["utc_offset_seconds"] = 0

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_missing_utc_offset(parse: Any, load: Any, var: str) -> None:
    data = load()
    del data["utc_offset_seconds"]

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_missing_time_array(parse: Any, load: Any, var: str) -> None:
    data = load()
    del data["hourly"]["time"]

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_missing_hourly(parse: Any, load: Any, var: str) -> None:
    data = load()
    del data["hourly"]

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_array_length_mismatch(parse: Any, load: Any, var: str) -> None:
    data = load()
    data["hourly"][var] = data["hourly"][var][:-1]

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_missing_variable_array(parse: Any, load: Any, var: str) -> None:
    data = load()
    del data["hourly"][var]

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize("bad", ["3.4", True, [1.0], {"v": 1}])
@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_non_numeric_element(parse: Any, load: Any, var: str, bad: Any) -> None:
    data = load()
    data["hourly"][var][0] = bad

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize("bad_time", ["2026-12-10 0時", "", None, 20261210])
@pytest.mark.parametrize(("parse", "load", "var"), _PARSERS)
def test_rejects_unparseable_time(parse: Any, load: Any, var: str, bad_time: Any) -> None:
    data = load()
    data["hourly"]["time"][1] = bad_time

    with pytest.raises(SourceFormatError):
        parse(_dump(data))


@pytest.mark.parametrize("body", ["", "not json", "[]", "null", '{"hourly": []}'])
@pytest.mark.parametrize(
    "parse", [pytest.param(parse_forecast, id="forecast"), pytest.param(parse_marine, id="marine")]
)
def test_rejects_non_object_or_invalid_json(parse: Any, body: str) -> None:
    with pytest.raises(SourceFormatError):
        parse(body)


@pytest.mark.parametrize("unit", ["km/h", "mp/h", "kn"])
def test_parse_forecast_rejects_non_ms_wind_speed_unit(unit: str) -> None:
    data = _forecast()
    data["hourly_units"]["wind_speed_10m"] = unit

    with pytest.raises(SourceFormatError):
        parse_forecast(_dump(data))


def test_parse_forecast_rejects_non_ms_gust_unit() -> None:
    data = _forecast()
    data["hourly_units"]["wind_gusts_10m"] = "km/h"

    with pytest.raises(SourceFormatError):
        parse_forecast(_dump(data))


def test_parse_forecast_rejects_missing_hourly_units() -> None:
    data = _forecast()
    del data["hourly_units"]

    with pytest.raises(SourceFormatError):
        parse_forecast(_dump(data))


def test_parse_forecast_rejects_non_integral_weather_code() -> None:
    data = _forecast()
    data["hourly"]["weather_code"][0] = 3.5

    with pytest.raises(SourceFormatError):
        parse_forecast(_dump(data))


@pytest.mark.parametrize("field", ["latitude", "longitude"])
def test_parse_marine_rejects_missing_grid_coordinate(field: str) -> None:
    data = _marine()
    del data[field]

    with pytest.raises(SourceFormatError):
        parse_marine(_dump(data))


def test_parse_marine_rejects_non_numeric_grid_coordinate() -> None:
    data = _marine()
    data["latitude"] = "35.625"

    with pytest.raises(SourceFormatError):
        parse_marine(_dump(data))
