"""釣り場テーブル（``spots``）のマッピングのテスト（1.3, 2.2, 8.6）。

一時ファイル SQLite（conftest の ``db_engine`` / ``db_session``）だけを使う。
"""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import Base, build_engine, init_db
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE
from app.core.time import JST
from app.spots.models import SpotType
from app.spots.orm import SpotRecord

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)


def _record(**overrides: Any) -> SpotRecord:
    values: dict[str, Any] = {
        "name": "城ヶ島堤防",
        "lat": 35.13,
        "lon": 139.61,
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "memo": None,
        "tide_station_override": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return SpotRecord(**values)


def _insert(session: Session, **overrides: Any) -> SpotRecord:
    record = _record(**overrides)
    session.add(record)
    session.commit()
    return record


def _assert_rejected(session: Session, **overrides: Any) -> None:
    session.add(_record(**overrides))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


# --- テーブル定義 ---------------------------------------------------------------------------


def test_spot_record_uses_shared_base_and_spots_table() -> None:
    assert issubclass(SpotRecord, Base)
    assert SpotRecord.__tablename__ == "spots"
    assert Base.metadata.tables["spots"] is SpotRecord.__table__


def test_init_db_creates_spots_table_with_columns(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    assert "spots" in inspector.get_table_names()
    columns = {column["name"]: column for column in inspector.get_columns("spots")}
    assert set(columns) == {
        "id",
        "name",
        "lat",
        "lon",
        "spot_type",
        "sea_bearing_deg",
        "memo",
        "is_comparison_target",
        "tide_station_override",
        "created_at",
        "updated_at",
    }
    nullable = {name for name, column in columns.items() if column["nullable"]}
    assert nullable == {"memo", "tide_station_override"}
    assert inspector.get_pk_constraint("spots")["constrained_columns"] == ["id"]


def test_init_db_creates_database_file_with_spots_table(
    test_settings: Settings, db_path: Path
) -> None:
    assert not db_path.exists()
    engine = build_engine(test_settings)
    try:
        init_db(engine)
        assert db_path.is_file()
        assert "spots" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


# --- 保存と読み出し -------------------------------------------------------------------------


def test_insert_and_read_back_all_fields(db_session: Session) -> None:
    record = _insert(
        db_session,
        memo="夜はアジ",
        tide_station_override="TK",
        spot_type=SpotType.SURF,
        sea_bearing_deg=359,
    )
    record_id = record.id
    db_session.expunge_all()

    loaded = db_session.get(SpotRecord, record_id)
    assert loaded is not None
    assert isinstance(loaded.id, int)
    assert loaded.name == "城ヶ島堤防"
    assert loaded.lat == pytest.approx(35.13)
    assert loaded.lon == pytest.approx(139.61)
    assert loaded.spot_type is SpotType.SURF
    assert loaded.sea_bearing_deg == 359
    assert loaded.memo == "夜はアジ"
    assert loaded.tide_station_override == "TK"
    assert loaded.is_comparison_target is True


def test_spot_type_is_stored_as_value_string(db_session: Session) -> None:
    for index, spot_type in enumerate(SpotType):
        _insert(db_session, name=f"釣り場{index}", spot_type=spot_type)

    stored = db_session.execute(text("SELECT spot_type FROM spots ORDER BY id")).scalars().all()
    assert stored == ["breakwater", "rocky", "surf"]


def test_spot_type_rejects_unknown_value_at_database_level(db_session: Session) -> None:
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO spots (name, lat, lon, spot_type, sea_bearing_deg,"
                " is_comparison_target, created_at, updated_at)"
                " VALUES ('x', 35.0, 139.0, 'pier', 0, 1, '2026-01-01', '2026-01-01')"
            )
        )
    db_session.rollback()


def test_is_comparison_target_defaults_to_true(db_session: Session) -> None:
    record = _insert(db_session)
    assert record.is_comparison_target is True

    db_session.execute(
        text(
            "INSERT INTO spots (name, lat, lon, spot_type, sea_bearing_deg,"
            " created_at, updated_at)"
            " VALUES ('既定値', 35.0, 139.0, 'rocky', 0, '2026-01-01', '2026-01-01')"
        )
    )
    db_session.commit()
    flag = db_session.execute(
        text("SELECT is_comparison_target FROM spots WHERE name = '既定値'")
    ).scalar_one()
    assert flag == 1


def test_is_comparison_target_can_be_false(db_session: Session) -> None:
    record_id = _insert(db_session, is_comparison_target=False).id
    db_session.expunge_all()
    loaded = db_session.get(SpotRecord, record_id)
    assert loaded is not None
    assert loaded.is_comparison_target is False


def test_timestamps_round_trip_as_asia_tokyo_aware(db_session: Session) -> None:
    created = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    updated = datetime(2026, 12, 2, 10, 30, tzinfo=timezone(timedelta(hours=-5)))
    record_id = _insert(db_session, created_at=created, updated_at=updated).id
    db_session.expunge_all()

    loaded = db_session.get(SpotRecord, record_id)
    assert loaded is not None
    assert loaded.created_at == created
    assert loaded.updated_at == updated
    assert loaded.created_at.tzinfo == JST
    assert loaded.updated_at.tzinfo == JST
    stored = db_session.execute(text("SELECT created_at FROM spots")).scalar_one()
    assert str(stored).startswith("2026-12-01 03:00:00")


def test_naive_timestamp_is_rejected(db_session: Session) -> None:
    db_session.add(_record(created_at=datetime(2026, 12, 1, 12, 0)))
    with pytest.raises(StatementError) as exc_info:
        db_session.commit()
    assert isinstance(exc_info.value.orig, ValueError)
    db_session.rollback()


# --- 制約 -----------------------------------------------------------------------------------


def test_duplicate_name_violates_unique_constraint(db_session: Session) -> None:
    _insert(db_session, name="城ヶ島堤防")
    _assert_rejected(db_session, name="城ヶ島堤防", lat=35.5)

    names = db_session.execute(select(SpotRecord.name)).scalars().all()
    assert names == ["城ヶ島堤防"]


def test_name_has_unique_index_only(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    unique_columns = [c["column_names"] for c in inspector.get_unique_constraints("spots")]
    unique_columns += [i["column_names"] for i in inspector.get_indexes("spots") if i["unique"]]
    assert unique_columns == [["name"]]


def test_column_lengths_follow_physical_model() -> None:
    columns = SpotRecord.__table__.columns
    assert columns["name"].type.length == 50
    assert columns["spot_type"].type.length == 16
    assert columns["tide_station_override"].type.length == 2


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("lat", JAPAN_LAT_RANGE[0]),
        ("lat", JAPAN_LAT_RANGE[1]),
        ("lon", JAPAN_LON_RANGE[0]),
        ("lon", JAPAN_LON_RANGE[1]),
        ("sea_bearing_deg", 0),
        ("sea_bearing_deg", 359),
    ],
)
def test_boundary_values_are_accepted(db_session: Session, field: str, value: float) -> None:
    record = _insert(db_session, **{field: value})
    assert record.id is not None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("lat", JAPAN_LAT_RANGE[0] - 0.001),
        ("lat", JAPAN_LAT_RANGE[1] + 0.001),
        ("lon", JAPAN_LON_RANGE[0] - 0.001),
        ("lon", JAPAN_LON_RANGE[1] + 0.001),
        ("sea_bearing_deg", -1),
        ("sea_bearing_deg", 360),
    ],
)
def test_out_of_range_values_violate_check_constraints(
    db_session: Session, field: str, value: float
) -> None:
    _assert_rejected(db_session, **{field: value})
    assert db_session.execute(select(SpotRecord.id)).first() is None


def test_lat_lon_check_constraints_are_generated_from_geo_constants() -> None:
    sql_texts = [
        str(constraint.sqltext)
        for constraint in SpotRecord.__table__.constraints
        if hasattr(constraint, "sqltext")
    ]
    joined = " ".join(sql_texts)
    for bound in (*JAPAN_LAT_RANGE, *JAPAN_LON_RANGE):
        assert repr(bound) in joined
