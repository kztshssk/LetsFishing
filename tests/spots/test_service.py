"""釣り場サービスのテスト（一時ファイル SQLite）。

読み取り関数（4.1, 4.6, 7.1〜7.7）と書き込み関数
（1.3, 1.6, 1.7, 2.2, 4.5, 5.2〜5.5, 6.2, 6.4）。
"""

from datetime import datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session, sessionmaker

from app.core import time as core_time
from app.core.time import JST
from app.spots import service
from app.spots.models import SpotDTO, SpotType
from app.spots.orm import SpotRecord
from app.spots.schemas import SpotInput
from app.spots.service import (
    DuplicateSpotNameError,
    SpotNotFoundError,
    SpotRegistryError,
    create_spot,
    delete_spot,
    get_spot,
    list_comparison_targets,
    list_spots,
    set_comparison_target,
    update_spot,
)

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


# --- 書き込み関数（1.3, 1.6, 1.7, 2.2, 4.5, 5.2〜5.5, 6.2, 6.4） ---

LATER = NOW + timedelta(hours=3)


def _input(**overrides: Any) -> SpotInput:
    values: dict[str, Any] = {
        "name": "城ヶ島堤防",
        "lat": 35.13,
        "lon": 139.61,
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "memo": None,
        "is_comparison_target": True,
        "tide_station_override": None,
    }
    values.update(overrides)
    return SpotInput(**values)


@pytest.fixture
def fixed_now(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """``app.core.time.now_jst`` を固定する。先頭要素を書き換えると時刻が進む。"""
    current = [NOW]
    monkeypatch.setattr(core_time, "now_jst", lambda: current[0])
    return current


def _stored(db_engine: Engine, spot_id: int) -> SpotRecord | None:
    """書き込みに使ったセッションとは別のセッションで、保存済みの内容を読む。"""
    with Session(db_engine, expire_on_commit=False) as fresh:
        return fresh.get(SpotRecord, spot_id)


def _count(db_engine: Engine) -> int:
    with Session(db_engine) as fresh:
        return len(fresh.scalars(select(SpotRecord)).all())


def test_error_types_share_base_and_carry_context() -> None:
    not_found = SpotNotFoundError(42)
    duplicate = DuplicateSpotNameError("城ヶ島堤防")

    assert isinstance(not_found, SpotRegistryError)
    assert isinstance(duplicate, SpotRegistryError)
    assert not_found.spot_id == 42
    assert duplicate.name == "城ヶ島堤防"


# create_spot


def test_create_spot_saves_all_attributes_and_returns_dto(
    db_session: Session, db_engine: Engine, fixed_now: list[datetime]
) -> None:
    created = create_spot(
        db_session,
        _input(
            name="伊豆の磯",
            lat=34.6,
            lon=138.9,
            spot_type=SpotType.ROCKY,
            sea_bearing_deg=225,
            memo="足場が高い",
            is_comparison_target=False,
            tide_station_override="TK",
        ),
    )

    assert type(created) is SpotDTO
    assert created == SpotDTO(
        id=created.id,
        name="伊豆の磯",
        lat=34.6,
        lon=138.9,
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=225,
        memo="足場が高い",
        is_comparison_target=False,
        tide_station_override="TK",
    )
    stored = _stored(db_engine, created.id)
    assert stored is not None
    assert stored.name == "伊豆の磯"
    assert stored.memo == "足場が高い"  # 1.6
    assert stored.tide_station_override == "TK"  # 1.7
    assert stored.created_at == NOW
    assert stored.updated_at == NOW
    assert stored.updated_at.utcoffset() == timedelta(hours=9)


def test_create_spot_commits_so_other_sessions_see_it(
    db_session: Session, session_factory: sessionmaker[Session]
) -> None:
    created = create_spot(db_session, _input())

    with session_factory() as other:
        assert list_spots(other) == [created]


def test_create_spot_with_duplicate_name_raises_and_saves_nothing(
    db_session: Session, db_engine: Engine
) -> None:
    create_spot(db_session, _input(name="同じ名前"))

    with pytest.raises(DuplicateSpotNameError) as exc_info:
        create_spot(db_session, _input(name="同じ名前", lat=40.0))

    assert exc_info.value.name == "同じ名前"
    assert _count(db_engine) == 1
    # 失敗後もセッションは使える（ロールバック済み）
    assert [spot.name for spot in list_spots(db_session)] == ["同じ名前"]


def test_create_spot_converts_unique_violation_from_race_to_duplicate_error(
    db_session: Session,
    session_factory: sessionmaker[Session],
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事前確認をすり抜けた同時登録でも、一意制約違反は重複エラーになる。"""
    with session_factory() as other:
        create_spot(other, _input(name="競合"))
    monkeypatch.setattr(service, "_name_taken", lambda *args, **kwargs: False)

    with pytest.raises(DuplicateSpotNameError) as exc_info:
        create_spot(db_session, _input(name="競合"))

    assert exc_info.value.name == "競合"
    assert isinstance(exc_info.value.__cause__, IntegrityError)
    assert _count(db_engine) == 1
    assert [spot.name for spot in list_spots(db_session)] == ["競合"]


def test_create_spot_propagates_database_errors_and_rolls_back(
    db_session: Session, db_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DB 側の失敗は変換せずそのまま送出し、何も保存しない。"""
    monkeypatch.setattr(core_time, "now_jst", lambda: datetime(2026, 12, 9, 9, 0))  # naive

    with pytest.raises(StatementError) as exc_info:
        create_spot(db_session, _input())

    assert not isinstance(exc_info.value, SpotRegistryError)
    assert _count(db_engine) == 0
    assert list_spots(db_session) == []


# update_spot


def test_update_spot_overwrites_attributes_and_updated_at_only(
    db_session: Session, db_engine: Engine, fixed_now: list[datetime]
) -> None:
    created = create_spot(db_session, _input(name="旧名", memo="旧メモ"))
    fixed_now[0] = LATER

    updated = update_spot(
        db_session,
        created.id,
        _input(
            name="新名",
            lat=34.0,
            lon=135.0,
            spot_type=SpotType.SURF,
            sea_bearing_deg=0,
            memo="新メモ",
            is_comparison_target=False,
            tide_station_override="Z1",
        ),
    )

    assert updated == SpotDTO(
        id=created.id,
        name="新名",
        lat=34.0,
        lon=135.0,
        spot_type=SpotType.SURF,
        sea_bearing_deg=0,
        memo="新メモ",
        is_comparison_target=False,
        tide_station_override="Z1",
    )
    stored = _stored(db_engine, created.id)
    assert stored is not None
    assert stored.name == "新名"
    assert stored.created_at == NOW
    assert stored.updated_at == LATER


def test_update_spot_keeping_own_name_succeeds(db_session: Session) -> None:
    created = create_spot(db_session, _input(name="自分の名前", sea_bearing_deg=10))
    create_spot(db_session, _input(name="他の名前"))

    updated = update_spot(db_session, created.id, _input(name="自分の名前", sea_bearing_deg=20))

    assert updated.name == "自分の名前"
    assert updated.sea_bearing_deg == 20


def test_update_spot_to_other_spots_name_raises_duplicate_error(
    db_session: Session, db_engine: Engine
) -> None:
    target = create_spot(db_session, _input(name="対象", memo="元のまま"))
    create_spot(db_session, _input(name="既存"))

    with pytest.raises(DuplicateSpotNameError) as exc_info:
        update_spot(db_session, target.id, _input(name="既存", memo="変更"))

    assert exc_info.value.name == "既存"
    stored = _stored(db_engine, target.id)
    assert stored is not None
    assert stored.name == "対象"
    assert stored.memo == "元のまま"


def test_update_spot_converts_unique_violation_to_duplicate_error(
    db_session: Session, db_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = create_spot(db_session, _input(name="対象"))
    create_spot(db_session, _input(name="既存"))
    monkeypatch.setattr(service, "_name_taken", lambda *args, **kwargs: False)

    with pytest.raises(DuplicateSpotNameError):
        update_spot(db_session, target.id, _input(name="既存"))

    stored = _stored(db_engine, target.id)
    assert stored is not None
    assert stored.name == "対象"


def test_update_spot_with_empty_tide_station_clears_override(
    db_session: Session, db_engine: Engine
) -> None:
    created = create_spot(db_session, _input(tide_station_override="TK"))

    updated = update_spot(db_session, created.id, _input(tide_station_override=None))

    assert updated.tide_station_override is None
    stored = _stored(db_engine, created.id)
    assert stored is not None
    assert stored.tide_station_override is None


def test_update_spot_with_missing_id_raises_not_found(db_session: Session) -> None:
    created = create_spot(db_session, _input())
    missing_id = created.id + 1000

    with pytest.raises(SpotNotFoundError) as exc_info:
        update_spot(db_session, missing_id, _input(name="別名"))

    assert exc_info.value.spot_id == missing_id
    assert [spot.name for spot in list_spots(db_session)] == ["城ヶ島堤防"]


# set_comparison_target


def test_set_comparison_target_changes_only_flag_and_updated_at(
    db_session: Session, db_engine: Engine, fixed_now: list[datetime]
) -> None:
    created = create_spot(db_session, _input(memo="メモ", tide_station_override="TK"))
    fixed_now[0] = LATER

    off = set_comparison_target(db_session, created.id, False)

    assert off == created.model_copy(update={"is_comparison_target": False})
    stored = _stored(db_engine, created.id)
    assert stored is not None
    assert stored.is_comparison_target is False
    assert stored.created_at == NOW
    assert stored.updated_at == LATER
    assert list_comparison_targets(db_session) == []

    on = set_comparison_target(db_session, created.id, True)

    assert on == created
    assert list_comparison_targets(db_session) == [created]


def test_set_comparison_target_with_missing_id_raises_not_found(db_session: Session) -> None:
    with pytest.raises(SpotNotFoundError) as exc_info:
        set_comparison_target(db_session, 999, False)

    assert exc_info.value.spot_id == 999


# delete_spot


def test_delete_spot_removes_spot(db_session: Session, db_engine: Engine) -> None:
    keep = create_spot(db_session, _input(name="残す"))
    remove = create_spot(db_session, _input(name="消す"))

    assert delete_spot(db_session, remove.id) is None

    assert _stored(db_engine, remove.id) is None
    assert get_spot(db_session, remove.id) is None
    assert list_spots(db_session) == [keep]


def test_delete_spot_with_missing_id_raises_not_found(
    db_session: Session, db_engine: Engine
) -> None:
    created = create_spot(db_session, _input())
    delete_spot(db_session, created.id)

    with pytest.raises(SpotNotFoundError) as exc_info:
        delete_spot(db_session, created.id)

    assert exc_info.value.spot_id == created.id
    assert _count(db_engine) == 0


def test_create_spot_propagates_non_name_integrity_error(
    db_session: Session, db_engine: Engine
) -> None:
    """名前以外の制約違反（CHECK）は重複エラーに変換せず、そのまま送出する。"""
    invalid = SpotInput.model_construct(**{**_input().model_dump(), "lat": 10.0})

    with pytest.raises(IntegrityError):
        create_spot(db_session, invalid)

    assert _count(db_engine) == 0
