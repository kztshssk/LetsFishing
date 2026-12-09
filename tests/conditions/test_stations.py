"""TideStationRegistry（stations.py）の単体テスト（要件 4.1, 4.2, 4.3, 4.7）。

同梱マスタ ``app/conditions/data/tide_stations.csv`` は、気象庁「潮位表掲載地点一覧表（2026年）」
（https://www.data.jma.go.jp/kaiyou/db/tide/suisan/station.php 、2026-12-10 取得、全 239 地点）の
地点記号・掲載地点名・緯度・経度（度分）を 10 進度（小数第 4 位）に変換して作成した。
"""

import math
import re
from pathlib import Path

import pytest

from app.conditions.domain.geo import haversine_km, is_within_japan_area
from app.conditions.models import StationSelection, TideFallbackReason
from app.conditions.settings import DEFAULT_STATION_MASTER_PATH
from app.conditions.stations import (
    StationMasterError,
    StationResolution,
    TideStation,
    TideStationRegistry,
)
from app.core.geo import TIDE_STATION_CODE_PATTERN

# 東京（TK: 35.65, 139.77）の近く（晴海付近）
NEAR_TOKYO = (35.66, 139.78)


@pytest.fixture
def registry(sample_stations_csv: Path) -> TideStationRegistry:
    return TideStationRegistry.from_csv(sample_stations_csv, max_distance_km=50.0)


def _write_csv(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "stations.csv"
    path.write_text(content, encoding="utf-8")
    return path


# --- 読み込み ---------------------------------------------------------------


def test_from_csv_loads_sample_stations(registry: TideStationRegistry) -> None:
    assert registry.stations == (
        TideStation(code="TK", name="東京", lat=35.65, lon=139.77),
        TideStation(code="OS", name="大阪", lat=34.65, lon=135.43),
        TideStation(code="NG", name="名古屋", lat=35.08, lon=136.88),
    )


def test_from_csv_rejects_duplicate_code(tmp_path: Path) -> None:
    path = _write_csv(tmp_path, "code,name,lat,lon\nTK,東京,35.65,139.77\nTK,東京2,35.0,139.0\n")
    with pytest.raises(StationMasterError, match="TK"):
        TideStationRegistry.from_csv(path, max_distance_km=50.0)


@pytest.mark.parametrize(
    "content",
    [
        "code,name,lat,lon\nTK,東京,35.65\n",  # 列が足りない
        "code,name,lat,lon\nTK,東京,,139.77\n",  # 緯度が空
        "code,name,lat,lon\n,東京,35.65,139.77\n",  # 地点記号が空
        "code,name,lat,lon\nTK,,35.65,139.77\n",  # 地点名が空
        "code,name,lat,lon\nTK,東京,abc,139.77\n",  # 数値でない
        "code,name,lat,lon\nTK,東京,35.65,139.77,extra\n",  # 列が多い
        "code,name,lat\nTK,東京,35.65\n",  # ヘッダーに lon がない
        "",  # 空ファイル
    ],
)
def test_from_csv_rejects_malformed_rows(tmp_path: Path, content: str) -> None:
    path = _write_csv(tmp_path, content)
    with pytest.raises(StationMasterError):
        TideStationRegistry.from_csv(path, max_distance_km=50.0)


def test_from_csv_missing_file_is_load_error(tmp_path: Path) -> None:
    with pytest.raises(StationMasterError):
        TideStationRegistry.from_csv(tmp_path / "missing.csv", max_distance_km=50.0)


def test_init_rejects_duplicate_code() -> None:
    station = TideStation(code="TK", name="東京", lat=35.65, lon=139.77)
    with pytest.raises(StationMasterError):
        TideStationRegistry([station, station], max_distance_km=50.0)


# --- 上書き（要件 4.1） -------------------------------------------------------


def test_override_code_in_master_uses_master_attributes(registry: TideStationRegistry) -> None:
    lat, lon = NEAR_TOKYO
    result = registry.resolve(lat, lon, override_code="OS")

    assert result.no_station_reason is None
    station = result.station
    assert station is not None
    assert station.code == "OS"
    assert station.name == "大阪"
    assert (station.lat, station.lon) == (34.65, 135.43)
    assert station.selection is StationSelection.OVERRIDE
    # 上書き時は上限距離（50 km）を適用しない: 東京付近から大阪は約 400 km
    assert station.distance_km is not None
    assert station.distance_km > 50.0
    assert math.isclose(station.distance_km, haversine_km(lat, lon, 34.65, 135.43))


def test_override_code_not_in_master_is_used_without_attributes(
    registry: TideStationRegistry,
) -> None:
    result = registry.resolve(*NEAR_TOKYO, override_code="ZZ")

    assert result.no_station_reason is None
    station = result.station
    assert station is not None
    assert station.code == "ZZ"
    assert station.name is None
    assert station.lat is None
    assert station.lon is None
    assert station.distance_km is None
    assert station.selection is StationSelection.OVERRIDE


# --- 最寄り（要件 4.2） -------------------------------------------------------


def test_nearest_station_is_selected_without_override(registry: TideStationRegistry) -> None:
    lat, lon = NEAR_TOKYO
    result = registry.resolve(lat, lon, override_code=None)

    assert result.no_station_reason is None
    station = result.station
    assert station is not None
    assert station.code == "TK"
    assert station.name == "東京"
    assert (station.lat, station.lon) == (35.65, 139.77)
    assert station.selection is StationSelection.NEAREST
    assert station.distance_km is not None
    assert math.isclose(station.distance_km, haversine_km(lat, lon, 35.65, 139.77))
    assert station.distance_km < 2.0


def test_nearest_picks_closest_among_several(registry: TideStationRegistry) -> None:
    # 名古屋港付近 → NG（大阪・東京より近い）
    result = registry.resolve(35.05, 136.85, override_code=None)
    assert result.station is not None
    assert result.station.code == "NG"


# --- 上限距離（要件 4.3） -----------------------------------------------------


def test_nearest_beyond_max_distance_is_no_station(registry: TideStationRegistry) -> None:
    # 八丈島付近: 最寄りの東京でも 50 km を大きく超える
    result = registry.resolve(33.1, 139.8, override_code=None)
    assert result == StationResolution(
        station=None,
        no_station_reason=TideFallbackReason.NO_STATION_IN_RANGE,
    )


def test_max_distance_boundary_is_inclusive(sample_stations_csv: Path) -> None:
    lat, lon = NEAR_TOKYO
    distance = haversine_km(lat, lon, 35.65, 139.77)

    at_limit = TideStationRegistry.from_csv(sample_stations_csv, max_distance_km=distance)
    result = at_limit.resolve(lat, lon, override_code=None)
    assert result.station is not None
    assert result.station.code == "TK"

    below_limit = TideStationRegistry.from_csv(sample_stations_csv, max_distance_km=distance * 0.99)
    result = below_limit.resolve(lat, lon, override_code=None)
    assert result.station is None
    assert result.no_station_reason is TideFallbackReason.NO_STATION_IN_RANGE


def test_empty_master_without_override_is_no_station() -> None:
    registry = TideStationRegistry([], max_distance_km=50.0)
    result = registry.resolve(*NEAR_TOKYO, override_code=None)
    assert result.station is None
    assert result.no_station_reason is TideFallbackReason.NO_STATION_IN_RANGE


# --- 同梱マスタ（要件 4.7） ---------------------------------------------------


def test_bundled_master_loads_all_rows() -> None:
    registry = TideStationRegistry.from_csv(DEFAULT_STATION_MASTER_PATH, max_distance_km=50.0)
    stations = {s.code: s for s in registry.stations}

    # 2026 年版の掲載地点数
    assert len(stations) == 239
    # 一覧表の度分（東京 35゜39' 139゜46'、大阪 34゜39' 135゜26'、那覇 26゜13' 127゜40'）
    assert stations["TK"] == TideStation(code="TK", name="東京", lat=35.65, lon=139.7667)
    assert stations["OS"] == TideStation(code="OS", name="大阪", lat=34.65, lon=135.4333)
    assert stations["NH"] == TideStation(code="NH", name="那覇", lat=26.2167, lon=127.6667)


def test_bundled_master_codes_and_coordinates_are_valid() -> None:
    registry = TideStationRegistry.from_csv(DEFAULT_STATION_MASTER_PATH, max_distance_km=50.0)
    for station in registry.stations:
        assert re.fullmatch(TIDE_STATION_CODE_PATTERN, station.code), station
        assert is_within_japan_area(station.lat, station.lon), station
