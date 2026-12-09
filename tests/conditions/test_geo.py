"""GeoCalc（domain/geo.py）の単体テスト（要件 1.5, 3.2, 4.2, 7.1）。"""

import math

import pytest

from app.conditions.domain.geo import haversine_km, is_within_japan_area, round_coord
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE

# 東京駅・大阪駅（大円距離は約 403 km）
TOKYO = (35.681236, 139.767125)
OSAKA = (34.702485, 135.495951)


class TestHaversineKm:
    def test_tokyo_osaka_known_distance(self) -> None:
        distance = haversine_km(*TOKYO, *OSAKA)
        assert 397.0 <= distance <= 405.0

    def test_same_point_is_zero(self) -> None:
        assert haversine_km(*TOKYO, *TOKYO) == pytest.approx(0.0, abs=1e-9)

    def test_symmetric(self) -> None:
        assert haversine_km(*TOKYO, *OSAKA) == pytest.approx(haversine_km(*OSAKA, *TOKYO))

    def test_one_degree_of_latitude_uses_earth_radius_6371(self) -> None:
        # 子午線上の 1 度 = 2πR / 360（R = 6371.0 km）
        expected = 2 * math.pi * 6371.0 / 360
        assert haversine_km(35.0, 139.0, 36.0, 139.0) == pytest.approx(expected, rel=1e-9)


class TestIsWithinJapanArea:
    def test_inside(self) -> None:
        assert is_within_japan_area(*TOKYO) is True

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (JAPAN_LAT_RANGE[0], JAPAN_LON_RANGE[0]),
            (JAPAN_LAT_RANGE[1], JAPAN_LON_RANGE[1]),
            (JAPAN_LAT_RANGE[0], JAPAN_LON_RANGE[1]),
            (JAPAN_LAT_RANGE[1], JAPAN_LON_RANGE[0]),
        ],
    )
    def test_boundaries_are_inclusive(self, lat: float, lon: float) -> None:
        assert is_within_japan_area(lat, lon) is True

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (JAPAN_LAT_RANGE[0] - 0.0001, 139.0),
            (JAPAN_LAT_RANGE[1] + 0.0001, 139.0),
            (35.0, JAPAN_LON_RANGE[0] - 0.0001),
            (35.0, JAPAN_LON_RANGE[1] + 0.0001),
            (-35.0, -139.0),
        ],
    )
    def test_just_outside(self, lat: float, lon: float) -> None:
        assert is_within_japan_area(lat, lon) is False

    def test_uses_core_constants(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 数値を重複定義せず app.core.geo の定数を参照していること
        import app.conditions.domain.geo as geo

        monkeypatch.setattr(geo, "JAPAN_LAT_RANGE", (0.0, 1.0))
        assert geo.is_within_japan_area(35.0, 139.0) is False


class TestRoundCoord:
    @pytest.mark.parametrize(
        ("value", "decimals", "expected"),
        [
            (35.681236, 2, 35.68),
            (139.767125, 2, 139.77),
            (35.685, 2, 35.69),  # 半分は 0 から遠い方へ（銀行丸めにしない）
            (35.675, 2, 35.68),
            (35.68, 2, 35.68),
            (35.681236, 3, 35.681),
            (35.681236, 0, 36.0),
            (-0.125, 2, -0.13),
        ],
    )
    def test_rounds_to_decimals(self, value: float, decimals: int, expected: float) -> None:
        assert round_coord(value, decimals) == expected

    def test_nearby_coordinates_share_key(self) -> None:
        assert round_coord(35.6812, 2) == round_coord(35.6849, 2)

    def test_negative_decimals_rejected(self) -> None:
        with pytest.raises(ValueError):
            round_coord(35.0, -1)
