"""Open-Meteo の Forecast / Marine 応答 JSON のパーサー（OpenMeteoParsers）。

取得側（``OpenMeteoClient``）は ``timezone=Asia/Tokyo`` を指定するため、応答の ``hourly.time`` は
オフセットなしのローカル時刻文字列（例: ``"2026-12-10T00:00"``）で、``utc_offset_seconds`` は
32400 になる。パーサーはこのオフセットを確認したうえで各時刻に Asia/Tokyo を付与する。

- 欠損値（``null``）は ``None`` にし、0 や番兵値で代用しない
- Forecast の風速・最大瞬間風速は ``wind_speed_unit=ms`` 指定の m/s のみ受け付ける
- Marine は、要求座標ではなく応答の ``latitude`` / ``longitude``（実際に使われた格子点）を返す
- Marine の ``sea_level_height_msl``（平均海面基準、m）は cm に換算する（×100、0.1 cm に丸めて
  浮動小数点の端数を落とす）。気象庁潮位表（潮位表基準面）とは基準面が異なる値
- 構造の不正（JSON でない、``utc_offset_seconds`` の相違・欠落、``hourly`` / ``hourly.time`` の
  欠落、変数配列の欠落・長さの不一致、時刻の解釈不能、数値でない要素、単位の相違）は
  ``SourceFormatError``
"""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.conditions.parsing.errors import SourceFormatError
from app.core.time import JST

EXPECTED_UTC_OFFSET_SECONDS = 9 * 3600
WIND_SPEED_UNIT = "m/s"

FORECAST_VARIABLES = (
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "precipitation",
    "weather_code",
)
MARINE_VARIABLES = (
    "wave_height",
    "wave_direction",
    "wave_period",
    "swell_wave_height",
    "swell_wave_direction",
    "swell_wave_period",
    "sea_level_height_msl",
)
_WIND_SPEED_VARIABLES = ("wind_speed_10m", "wind_gusts_10m")

_CM_PER_M = 100


@dataclass(frozen=True)
class ForecastSeries:
    """Forecast API の時間別系列。各系列は ``times`` と同じ長さ。"""

    times: tuple[datetime, ...]  # Asia/Tokyo aware
    wind_speed_ms: tuple[float | None, ...]
    wind_direction_deg: tuple[float | None, ...]
    wind_gust_ms: tuple[float | None, ...]
    precipitation_mm: tuple[float | None, ...]
    weather_code: tuple[int | None, ...]


@dataclass(frozen=True)
class MarineSeries:
    """Marine API の時間別系列と、実際に使われた格子点。各系列は ``times`` と同じ長さ。"""

    grid_lat: float
    grid_lon: float
    times: tuple[datetime, ...]
    wave_height_m: tuple[float | None, ...]
    wave_direction_deg: tuple[float | None, ...]
    wave_period_s: tuple[float | None, ...]
    swell_wave_height_m: tuple[float | None, ...]
    swell_wave_direction_deg: tuple[float | None, ...]
    swell_wave_period_s: tuple[float | None, ...]
    sea_level_cm: tuple[float | None, ...]  # sea_level_height_msl(m) × 100


def parse_forecast(body: str) -> ForecastSeries:
    """Forecast API の応答本文をパースする。形式不正は ``SourceFormatError``。"""
    data = _load_object(body)
    _check_utc_offset(data)
    _check_wind_units(data)
    times, hourly = _hourly_arrays(data, FORECAST_VARIABLES)
    return ForecastSeries(
        times=times,
        wind_speed_ms=_series(hourly, "wind_speed_10m", _to_float),
        wind_direction_deg=_series(hourly, "wind_direction_10m", _to_float),
        wind_gust_ms=_series(hourly, "wind_gusts_10m", _to_float),
        precipitation_mm=_series(hourly, "precipitation", _to_float),
        weather_code=_series(hourly, "weather_code", _to_int),
    )


def parse_marine(body: str) -> MarineSeries:
    """Marine API の応答本文をパースする。形式不正は ``SourceFormatError``。"""
    data = _load_object(body)
    _check_utc_offset(data)
    grid_lat = _required_number(data, "latitude")
    grid_lon = _required_number(data, "longitude")
    times, hourly = _hourly_arrays(data, MARINE_VARIABLES)
    sea_level_m = _series(hourly, "sea_level_height_msl", _to_float)
    return MarineSeries(
        grid_lat=grid_lat,
        grid_lon=grid_lon,
        times=times,
        wave_height_m=_series(hourly, "wave_height", _to_float),
        wave_direction_deg=_series(hourly, "wave_direction", _to_float),
        wave_period_s=_series(hourly, "wave_period", _to_float),
        swell_wave_height_m=_series(hourly, "swell_wave_height", _to_float),
        swell_wave_direction_deg=_series(hourly, "swell_wave_direction", _to_float),
        swell_wave_period_s=_series(hourly, "swell_wave_period", _to_float),
        sea_level_cm=tuple(None if m is None else round(m * _CM_PER_M, 1) for m in sea_level_m),
    )


def _load_object(body: str) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except (ValueError, TypeError) as exc:
        raise SourceFormatError(f"response is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SourceFormatError("response is not a JSON object")
    return data


def _check_utc_offset(data: dict[str, Any]) -> None:
    offset = data.get("utc_offset_seconds")
    if isinstance(offset, bool) or offset != EXPECTED_UTC_OFFSET_SECONDS:
        raise SourceFormatError(
            f"utc_offset_seconds must be {EXPECTED_UTC_OFFSET_SECONDS} (Asia/Tokyo), got {offset!r}"
        )


def _check_wind_units(data: dict[str, Any]) -> None:
    units = data.get("hourly_units")
    if not isinstance(units, dict):
        raise SourceFormatError("hourly_units is missing")
    for var in _WIND_SPEED_VARIABLES:
        if units.get(var) != WIND_SPEED_UNIT:
            raise SourceFormatError(
                f"unit of {var} must be {WIND_SPEED_UNIT!r}, got {units.get(var)!r}"
            )


def _hourly_arrays(
    data: dict[str, Any], variables: tuple[str, ...]
) -> tuple[tuple[datetime, ...], dict[str, list[Any]]]:
    hourly = data.get("hourly")
    if not isinstance(hourly, dict):
        raise SourceFormatError("hourly is missing")
    raw_times = hourly.get("time")
    if not isinstance(raw_times, list):
        raise SourceFormatError("hourly.time is missing")
    times = tuple(_to_jst(value, i) for i, value in enumerate(raw_times))

    arrays: dict[str, list[Any]] = {}
    for var in variables:
        values = hourly.get(var)
        if not isinstance(values, list):
            raise SourceFormatError(f"hourly.{var} is missing")
        if len(values) != len(times):
            raise SourceFormatError(
                f"hourly.{var} has {len(values)} values but hourly.time has {len(times)}"
            )
        arrays[var] = values
    return times, arrays


def _to_jst(value: Any, index: int) -> datetime:
    if not isinstance(value, str):
        raise SourceFormatError(f"hourly.time[{index}] is not a string: {value!r}")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise SourceFormatError(f"hourly.time[{index}] is not ISO 8601: {value!r}") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=JST)
    return parsed.astimezone(JST)


def _series[T](
    hourly: dict[str, list[Any]], var: str, convert: Callable[[Any, str], T]
) -> tuple[T | None, ...]:
    return tuple(
        None if value is None else convert(value, f"hourly.{var}[{i}]")
        for i, value in enumerate(hourly[var])
    )


def _to_float(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SourceFormatError(f"{where} is not a number: {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise SourceFormatError(f"{where} is not finite: {value!r}")
    return result


def _to_int(value: Any, where: str) -> int:
    if isinstance(value, bool):
        raise SourceFormatError(f"{where} is not an integer: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise SourceFormatError(f"{where} is not an integer: {value!r}")


def _required_number(data: dict[str, Any], key: str) -> float:
    if data.get(key) is None:
        raise SourceFormatError(f"{key} is missing")
    return _to_float(data[key], key)
