"""釣り場サービスのテスト（一時ファイル SQLite）。

読み取り関数（4.1, 4.6, 7.1〜7.7）。書き込み関数のテストは 3.2 で追加する。
"""

from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.time import JST
from app.spots.models import SpotDTO, SpotType
from app.spots.orm import SpotRecord
from app.spots.service import get_spot, list_comparison_targets, list_spots

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)


def _insert(session: Session, **overrides: Any) -> SpotRecord:
    values: dict[str, Any] = {
        "name": "城ヶ島堤防",
        "lat": 35.13,
        "lon": 139.61,
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "memo": None,
        "is_comparison_target": True,
        "tide_station_override": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    record = SpotRecord(**values)
    session.add(record)
    session.commit()
    return record


# --- list_spots ---


def test_list_spots_returns_empty_list_when_no_spots(db_session: Session) -> None:
    assert list_spots(db_session) == []


def test_list_spots_returns_all_spots_ordered_by_name(db_session: Session) -> None:
    _insert(db_session, name="c-spot")
    _insert(db_session, name="a-spot", is_comparison_target=False)
    _insert(db_session, name="b-spot")

    spots = list_spots(db_session)

    assert [spot.name for spot in spots] == ["a-spot", "b-spot", "c-spot"]
    assert all(isinstance(spot, SpotDTO) for spot in spots)


def test_list_spots_returns_dto_with_all_attributes(db_session: Session) -> None:
    record = _insert(
        db_session,
        name="伊豆の磯",
        lat=34.6,
        lon=138.9,
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=225,
        memo="足場が高い",
        is_comparison_target=False,
        tide_station_override="TK",
    )

    (spot,) = list_spots(db_session)

    assert spot == SpotDTO(
        id=record.id,
        name="伊豆の磯",
        lat=34.6,
        lon=138.9,
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=225,
        memo="足場が高い",
        is_comparison_target=False,
        tide_station_override="TK",
    )
    assert spot.spot_type is SpotType.ROCKY


def test_list_spots_returns_none_for_missing_memo_and_tide_station(db_session: Session) -> None:
    _insert(db_session, memo=None, tide_station_override=None)

    (spot,) = list_spots(db_session)

    assert spot.memo is None
    assert spot.tide_station_override is None


def test_list_spots_reads_latest_content_on_each_call(
    session_factory: sessionmaker[Session],
) -> None:
    """別セッションで追加・変更した内容が次の呼び出しに反映される（4.6）。"""
    with session_factory() as reader:
        assert list_spots(reader) == []

    with session_factory() as writer:
        record = _insert(writer, name="first")
        record_id = record.id

    with session_factory() as reader:
        assert [spot.name for spot in list_spots(reader)] == ["first"]

    with session_factory() as writer:
        stored = writer.get(SpotRecord, record_id)
        assert stored is not None
        stored.name = "renamed"
        writer.commit()

    with session_factory() as reader:
        assert [spot.name for spot in list_spots(reader)] == ["renamed"]


# --- list_comparison_targets ---


def test_list_comparison_targets_returns_only_flagged_spots_in_name_order(
    db_session: Session,
) -> None:
    _insert(db_session, name="d-spot")
    _insert(db_session, name="b-spot", is_comparison_target=False)
    _insert(db_session, name="a-spot")
    _insert(db_session, name="c-spot", is_comparison_target=False)

    targets = list_comparison_targets(db_session)

    assert [spot.name for spot in targets] == ["a-spot", "d-spot"]
    assert all(isinstance(spot, SpotDTO) for spot in targets)
    assert all(spot.is_comparison_target for spot in targets)


def test_list_comparison_targets_matches_list_spots_attributes_and_order(
    db_session: Session,
) -> None:
    _insert(db_session, name="z-spot", spot_type=SpotType.SURF, tide_station_override="Z1")
    _insert(db_session, name="m-spot", is_comparison_target=False)
    _insert(db_session, name="k-spot", memo="メモ")

    expected = [spot for spot in list_spots(db_session) if spot.is_comparison_target]

    assert list_comparison_targets(db_session) == expected


def test_list_comparison_targets_returns_empty_list_when_no_flagged_spot(
    db_session: Session,
) -> None:
    _insert(db_session, is_comparison_target=False)

    assert list_comparison_targets(db_session) == []


# --- get_spot ---


def test_get_spot_returns_dto_for_existing_id(db_session: Session) -> None:
    _insert(db_session, name="other")
    record = _insert(
        db_session,
        name="九十九里サーフ",
        lat=35.5,
        lon=140.45,
        spot_type=SpotType.SURF,
        sea_bearing_deg=90,
        memo="遠浅",
        tide_station_override="CS",
    )

    spot = get_spot(db_session, record.id)

    assert spot == SpotDTO(
        id=record.id,
        name="九十九里サーフ",
        lat=35.5,
        lon=140.45,
        spot_type=SpotType.SURF,
        sea_bearing_deg=90,
        memo="遠浅",
        is_comparison_target=True,
        tide_station_override="CS",
    )


def test_get_spot_returns_none_for_missing_id(db_session: Session) -> None:
    record = _insert(db_session)

    assert get_spot(db_session, record.id + 1000) is None


def test_get_spot_returns_none_when_table_is_empty(db_session: Session) -> None:
    assert get_spot(db_session, 1) is None


# --- 読み取り専用（7.7） ---


def test_returned_dto_is_not_an_orm_record(db_session: Session) -> None:
    record = _insert(db_session)

    results: list[object] = [
        *list_spots(db_session),
        *list_comparison_targets(db_session),
        get_spot(db_session, record.id),
    ]

    assert results
    for result in results:
        assert type(result) is SpotDTO
        assert not isinstance(result, SpotRecord)


def test_modifying_returned_dto_does_not_change_stored_spot(
    db_session: Session, db_engine: Engine
) -> None:
    record = _insert(db_session, name="original", memo="元のメモ")

    spot = get_spot(db_session, record.id)
    assert spot is not None
    with pytest.raises(ValidationError):
        spot.name = "changed"  # type: ignore[misc]

    copied = spot.model_copy(update={"name": "changed", "memo": "書き換え"})
    assert copied.name == "changed"

    (listed,) = list_spots(db_session)
    with pytest.raises(ValidationError):
        listed.memo = "書き換え"  # type: ignore[misc]

    with Session(db_engine) as fresh:
        stored = fresh.scalars(select(SpotRecord)).one()
        assert stored.name == "original"
        assert stored.memo == "元のメモ"

    assert get_spot(db_session, record.id) == spot
