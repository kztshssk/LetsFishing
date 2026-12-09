"""parse_spot_form（フォーム入力の検証と正規化）の単体テスト。

対象要件: 1.5, 1.6, 1.7, 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.10, 3.1, 5.3
"""

import pytest

from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE
from app.spots.models import SpotType
from app.spots.schemas import (
    MEMO_MAX_LEN,
    NAME_MAX_LEN,
    SpotInput,
    parse_spot_form,
)

MSG_LOCATION_MISSING = "地図をクリックして位置を指定してください"
MSG_LOCATION_OUT_OF_RANGE = "日本周辺（緯度20〜46度、経度122〜154度）の範囲外です"


def _form(**overrides: str | None) -> dict[str, str]:
    """有効なフォーム値を作り、``None`` を渡したキーは未送信として取り除く。"""
    values: dict[str, str | None] = {
        "name": "テスト堤防",
        "lat": "35.0",
        "lon": "139.5",
        "spot_type": "breakwater",
        "sea_bearing_deg": "180",
        "memo": "",
        "is_comparison_target": "on",
        "tide_station_override": "",
    }
    values.update(overrides)
    return {k: v for k, v in values.items() if v is not None}


def _ok(form: dict[str, str]) -> SpotInput:
    result = parse_spot_form(form)
    assert isinstance(result, SpotInput), result
    return result


def _errors(form: dict[str, str]) -> dict[str, str]:
    result = parse_spot_form(form)
    assert isinstance(result, dict), result
    return result


class TestConstants:
    def test_length_limits(self) -> None:
        assert NAME_MAX_LEN == 50
        assert MEMO_MAX_LEN == 1000


class TestValidForm:
    def test_returns_normalized_spot_input(self) -> None:
        spot = _ok(_form())
        assert spot.name == "テスト堤防"
        assert spot.lat == 35.0
        assert spot.lon == 139.5
        assert spot.spot_type is SpotType.BREAKWATER
        assert spot.sea_bearing_deg == 180
        assert spot.memo is None
        assert spot.is_comparison_target is True
        assert spot.tide_station_override is None

    def test_spot_input_default_comparison_target_is_true(self) -> None:
        # 1.5: 新規登録時の比較対象フラグの初期値は「比較対象にする」
        assert SpotInput.model_fields["is_comparison_target"].default is True


class TestName:
    def test_strips_surrounding_whitespace(self) -> None:
        assert _ok(_form(name="  釣り場A　")).name == "釣り場A"

    @pytest.mark.parametrize("name", ["", "   ", "　"])
    def test_empty_is_error(self, name: str) -> None:
        assert "name" in _errors(_form(name=name))

    def test_missing_is_error(self) -> None:
        assert "name" in _errors(_form(name=None))

    def test_50_chars_ok(self) -> None:
        assert _ok(_form(name="あ" * 50)).name == "あ" * 50

    def test_51_chars_is_error(self) -> None:
        assert "name" in _errors(_form(name="あ" * 51))

    def test_length_is_counted_after_strip(self) -> None:
        assert _ok(_form(name=" " + "a" * 50 + " ")).name == "a" * 50


class TestLocation:
    @pytest.mark.parametrize(
        ("lat", "lon"),
        [("", "139.5"), ("35.0", ""), ("", ""), (None, "139.5"), ("35.0", None), (None, None)],
    )
    def test_missing_lat_or_lon(self, lat: str | None, lon: str | None) -> None:
        errors = _errors(_form(lat=lat, lon=lon))
        assert errors["location"] == MSG_LOCATION_MISSING
        assert "lat" not in errors
        assert "lon" not in errors

    @pytest.mark.parametrize(("lat", "lon"), [("abc", "139.5"), ("nan", "139.5"), ("35", "inf")])
    def test_unparsable_is_location_error(self, lat: str, lon: str) -> None:
        assert "location" in _errors(_form(lat=lat, lon=lon))

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [("20", "139.5"), ("46", "139.5"), ("35", "122"), ("35", "154"), ("20.0", "154.0")],
    )
    def test_boundaries_are_inclusive(self, lat: str, lon: str) -> None:
        spot = _ok(_form(lat=lat, lon=lon))
        assert spot.lat == float(lat)
        assert spot.lon == float(lon)

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            ("19.999", "139.5"),
            ("46.001", "139.5"),
            ("35", "121.999"),
            ("35", "154.001"),
            ("-35", "139.5"),
        ],
    )
    def test_out_of_range(self, lat: str, lon: str) -> None:
        assert _errors(_form(lat=lat, lon=lon))["location"] == MSG_LOCATION_OUT_OF_RANGE

    def test_range_message_built_from_geo_constants(self) -> None:
        assert JAPAN_LAT_RANGE == (20.0, 46.0)
        assert JAPAN_LON_RANGE == (122.0, 154.0)


class TestSpotType:
    @pytest.mark.parametrize("value", ["breakwater", "rocky", "surf"])
    def test_valid_types(self, value: str) -> None:
        assert _ok(_form(spot_type=value)).spot_type is SpotType(value)

    @pytest.mark.parametrize("value", ["", "pier", "堤防", "BREAKWATER"])
    def test_invalid_type_is_error(self, value: str) -> None:
        assert "spot_type" in _errors(_form(spot_type=value))

    def test_missing_type_is_error(self) -> None:
        assert "spot_type" in _errors(_form(spot_type=None))


class TestSeaBearing:
    @pytest.mark.parametrize(("raw", "expected"), [("0", 0), ("359", 359), (" 90 ", 90)])
    def test_valid(self, raw: str, expected: int) -> None:
        bearing = _ok(_form(sea_bearing_deg=raw)).sea_bearing_deg
        assert bearing == expected
        assert type(bearing) is int

    @pytest.mark.parametrize(
        "raw", ["-1", "360", "12.5", "90.0", "", "abc", "1_0", "１８０", "1e2"]
    )
    def test_invalid(self, raw: str) -> None:
        assert "sea_bearing_deg" in _errors(_form(sea_bearing_deg=raw))

    def test_missing_is_error(self) -> None:
        assert "sea_bearing_deg" in _errors(_form(sea_bearing_deg=None))


class TestMemo:
    @pytest.mark.parametrize("memo", ["", "   ", None])
    def test_empty_becomes_none(self, memo: str | None) -> None:
        assert _ok(_form(memo=memo)).memo is None

    def test_memo_is_kept(self) -> None:
        # 1.6: メモは釣り場と共に保存する
        assert _ok(_form(memo=" 足場良好\n駐車場あり ")).memo == "足場良好\n駐車場あり"

    def test_1000_chars_ok(self) -> None:
        assert _ok(_form(memo="あ" * 1000)).memo == "あ" * 1000

    def test_1001_chars_is_error(self) -> None:
        assert "memo" in _errors(_form(memo="あ" * 1001))


class TestComparisonTarget:
    @pytest.mark.parametrize("value", ["on", "true", "1"])
    def test_present_is_true(self, value: str) -> None:
        assert _ok(_form(is_comparison_target=value)).is_comparison_target is True

    def test_absent_is_false(self) -> None:
        # チェックボックスは未チェックだとキー自体が送信されない
        assert _ok(_form(is_comparison_target=None)).is_comparison_target is False


class TestTideStationOverride:
    def test_uppercased(self) -> None:
        # 1.7: 英大文字に揃える
        assert _ok(_form(tide_station_override="tk")).tide_station_override == "TK"

    @pytest.mark.parametrize(("raw", "expected"), [("TK", "TK"), (" q1 ", "Q1"), ("09", "09")])
    def test_valid_codes(self, raw: str, expected: str) -> None:
        assert _ok(_form(tide_station_override=raw)).tide_station_override == expected

    @pytest.mark.parametrize("raw", ["", "  ", None])
    def test_empty_becomes_none(self, raw: str | None) -> None:
        # 5.3: 空にすると上書き指定の解除（None）
        assert _ok(_form(tide_station_override=raw)).tide_station_override is None

    @pytest.mark.parametrize("raw", ["TOK", "T!", "T", "T-", "ＴＫ", "ß", "TK\n1"])
    def test_invalid_format_is_error(self, raw: str) -> None:
        assert "tide_station_override" in _errors(_form(tide_station_override=raw))

    def test_existence_is_not_checked(self) -> None:
        # 2.10: 形式だけを検証し、実在しない地点記号でも受け付ける
        assert _ok(_form(tide_station_override="ZZ")).tide_station_override == "ZZ"


class TestMultipleErrors:
    def test_all_field_errors_are_returned_together(self) -> None:
        errors = _errors(
            {
                "name": "",
                "lat": "",
                "lon": "",
                "spot_type": "pier",
                "sea_bearing_deg": "12.5",
                "memo": "x" * 1001,
                "tide_station_override": "TOK",
            }
        )
        assert set(errors) == {
            "name",
            "location",
            "spot_type",
            "sea_bearing_deg",
            "memo",
            "tide_station_override",
        }
        assert errors["location"] == MSG_LOCATION_MISSING
        assert all(isinstance(msg, str) and msg for msg in errors.values())

    def test_messages_are_japanese(self) -> None:
        errors = _errors(_form(name="", spot_type="x", sea_bearing_deg="360"))
        for key in ("name", "spot_type", "sea_bearing_deg"):
            assert any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in errors[key])
