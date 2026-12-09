"""SpotType（種別の列挙）と SpotDTO（公開 DTO）の単体テスト（1.4, 7.1, 7.5, 7.7）。"""

from enum import StrEnum

import pytest
from pydantic import ValidationError

from app.spots.models import SpotDTO, SpotType


def _make_dto(**overrides: object) -> SpotDTO:
    values: dict[str, object] = {
        "id": 1,
        "name": "テスト堤防",
        "lat": 35.0,
        "lon": 139.5,
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "memo": None,
        "is_comparison_target": True,
        "tide_station_override": None,
    }
    values.update(overrides)
    return SpotDTO(**values)  # type: ignore[arg-type]


class TestSpotType:
    def test_is_str_enum_with_three_members(self) -> None:
        assert issubclass(SpotType, StrEnum)
        assert [m.value for m in SpotType] == ["breakwater", "rocky", "surf"]

    @pytest.mark.parametrize(
        ("member", "value", "label"),
        [
            (SpotType.BREAKWATER, "breakwater", "堤防"),
            (SpotType.ROCKY, "rocky", "磯"),
            (SpotType.SURF, "surf", "サーフ"),
        ],
    )
    def test_value_and_japanese_label(self, member: SpotType, value: str, label: str) -> None:
        assert member.value == value
        assert member == value
        assert SpotType(value) is member
        assert member.label_ja == label

    def test_unknown_value_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            SpotType("pier")


class TestSpotDTO:
    def test_exposes_all_public_attributes(self) -> None:
        dto = _make_dto(memo="夜釣り向き", tide_station_override="TK", is_comparison_target=False)

        assert dto.id == 1
        assert dto.name == "テスト堤防"
        assert dto.lat == 35.0
        assert dto.lon == 139.5
        assert dto.spot_type is SpotType.BREAKWATER
        assert dto.sea_bearing_deg == 180
        assert dto.memo == "夜釣り向き"
        assert dto.is_comparison_target is False
        assert dto.tide_station_override == "TK"

    def test_field_names_match_public_contract(self) -> None:
        assert list(SpotDTO.model_fields) == [
            "id",
            "name",
            "lat",
            "lon",
            "spot_type",
            "sea_bearing_deg",
            "memo",
            "is_comparison_target",
            "tide_station_override",
        ]

    def test_spot_type_accepts_value_string(self) -> None:
        dto = _make_dto(spot_type="surf")
        assert dto.spot_type is SpotType.SURF

    @pytest.mark.parametrize(
        ("field", "new_value"),
        [
            ("name", "別名"),
            ("lat", 40.0),
            ("spot_type", SpotType.ROCKY),
            ("sea_bearing_deg", 90),
            ("memo", "書き換え"),
            ("is_comparison_target", False),
            ("tide_station_override", "ZZ"),
        ],
    )
    def test_assignment_is_rejected(self, field: str, new_value: object) -> None:
        dto = _make_dto()
        before = dto.model_dump()

        with pytest.raises(ValidationError):
            setattr(dto, field, new_value)

        assert dto.model_dump() == before

    def test_is_hashable_and_compares_by_value(self) -> None:
        assert _make_dto() == _make_dto()
        assert hash(_make_dto()) == hash(_make_dto())

    def test_json_dump_uses_enum_value_string(self) -> None:
        dumped = _make_dto(spot_type=SpotType.ROCKY).model_dump(mode="json")
        assert dumped["spot_type"] == "rocky"
