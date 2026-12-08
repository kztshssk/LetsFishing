"""core の DB 基盤のテスト（4.6, 8.5, 8.6）。

一時ファイル SQLite（``tmp_path``）だけを使う。テスト用テーブルは共通 ``Base.metadata`` に
一時的に追加し、終了時に取り除く（他のテストの DB に影響させない）。
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    Table,
    insert,
    inspect,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from starlette.requests import Request

from app.core.config import Settings
from app.core.db import (
    Base,
    TZDateTime,
    build_engine,
    get_session,
    init_db,
    session_scope,
)
from app.core.time import JST


@pytest.fixture
def test_tables() -> Iterator[tuple[Table, Table]]:
    """共通 Base.metadata に親子のテスト用テーブルを一時登録する。"""
    parent = Table(
        "core_db_test_parent",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("name", String(50), nullable=False),
        Column("happened_at", TZDateTime, nullable=True),
    )
    child = Table(
        "core_db_test_child",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("parent_id", Integer, ForeignKey("core_db_test_parent.id"), nullable=False),
    )
    try:
        yield parent, child
    finally:
        Base.metadata.remove(child)
        Base.metadata.remove(parent)


# --- Base -----------------------------------------------------------------------------------


def test_base_is_single_declarative_base() -> None:
    assert issubclass(Base, DeclarativeBase)


# --- build_engine / init_db -----------------------------------------------------------------


def test_build_engine_uses_settings_database_url(test_settings: Settings, db_path: Path) -> None:
    engine = build_engine(test_settings)
    try:
        assert engine.url.get_backend_name() == "sqlite"
        assert Path(engine.url.database or "") == db_path
    finally:
        engine.dispose()


def test_sqlite_connection_enables_foreign_keys(test_settings: Settings) -> None:
    engine = build_engine(test_settings)
    try:
        init_db(engine)
        with engine.connect() as conn:
            assert conn.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    finally:
        engine.dispose()


def test_foreign_key_violation_is_rejected(
    test_settings: Settings, test_tables: tuple[Table, Table]
) -> None:
    _, child = test_tables
    engine = build_engine(test_settings)
    try:
        init_db(engine)
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(insert(child).values(id=1, parent_id=999))
    finally:
        engine.dispose()


def test_init_db_creates_database_file_and_registered_tables(
    test_settings: Settings, db_path: Path, test_tables: tuple[Table, Table]
) -> None:
    assert not db_path.parent.exists()
    engine = build_engine(test_settings)
    try:
        init_db(engine)

        assert db_path.is_file()
        table_names = set(inspect(engine).get_table_names())
        assert {"core_db_test_parent", "core_db_test_child"} <= table_names
    finally:
        engine.dispose()


def test_init_db_twice_keeps_existing_data(
    test_settings: Settings, test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    engine = build_engine(test_settings)
    try:
        init_db(engine)
        with engine.begin() as conn:
            conn.execute(insert(parent).values(id=1, name="堤防A"))
    finally:
        engine.dispose()

    # 再起動相当: エンジンを作り直して再度初期化する
    engine = build_engine(test_settings)
    try:
        init_db(engine)
        with engine.connect() as conn:
            rows = conn.execute(select(parent.c.id, parent.c.name)).all()
        assert [tuple(r) for r in rows] == [(1, "堤防A")]
    finally:
        engine.dispose()


# --- TZDateTime -----------------------------------------------------------------------------


def test_tzdatetime_round_trip_returns_asia_tokyo_aware(
    db_session: Session, test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(db_session.get_bind())  # テスト用テーブルを追加作成（冪等）
    original = datetime(2026, 5, 1, 6, 30, tzinfo=timezone(timedelta(hours=-5)))

    db_session.execute(insert(parent).values(id=1, name="x", happened_at=original))
    db_session.commit()
    loaded = db_session.execute(select(parent.c.happened_at)).scalar_one()

    assert loaded == original
    assert loaded.tzinfo == JST
    assert loaded.utcoffset() == timedelta(hours=9)
    assert loaded.hour == 20  # 06:30-05:00 = 11:30Z = 20:30 JST


def test_tzdatetime_stores_naive_utc(db_session: Session, test_tables: tuple[Table, Table]) -> None:
    parent, _ = test_tables
    init_db(db_session.get_bind())
    jst_value = datetime(2026, 5, 1, 9, 0, tzinfo=JST)

    db_session.execute(insert(parent).values(id=1, name="x", happened_at=jst_value))
    db_session.commit()
    raw = db_session.execute(
        text("SELECT happened_at FROM core_db_test_parent WHERE id = 1")
    ).scalar_one()

    assert str(raw).startswith("2026-05-01 00:00:00")


def test_tzdatetime_rejects_naive_datetime(
    db_session: Session, test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(db_session.get_bind())

    with pytest.raises(StatementError) as exc_info:
        db_session.execute(
            insert(parent).values(id=1, name="x", happened_at=datetime(2026, 5, 1, 9, 0))
        )
    assert isinstance(exc_info.value.orig, ValueError)


def test_tzdatetime_passes_none_through(
    db_session: Session, test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(db_session.get_bind())

    db_session.execute(insert(parent).values(id=1, name="x", happened_at=None))
    db_session.commit()

    assert db_session.execute(select(parent.c.happened_at)).scalar_one() is None


def test_tzdatetime_utc_input_round_trip(
    db_session: Session, test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(db_session.get_bind())
    original = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)

    db_session.execute(insert(parent).values(id=1, name="x", happened_at=original))
    db_session.commit()
    loaded = db_session.execute(select(parent.c.happened_at)).scalar_one()

    assert loaded == original
    assert (loaded.year, loaded.month, loaded.day, loaded.hour) == (2027, 1, 1, 5)
    assert loaded.tzinfo == JST


# --- session_scope --------------------------------------------------------------------------


def test_session_scope_commits_on_success(
    session_factory: sessionmaker[Session], test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(session_factory.kw["bind"])

    with session_scope(session_factory) as session:
        session.execute(insert(parent).values(id=1, name="ok"))

    with session_factory() as check:
        assert check.execute(select(parent.c.name)).scalars().all() == ["ok"]


def test_session_scope_rolls_back_on_exception_and_reraises(
    session_factory: sessionmaker[Session], test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(session_factory.kw["bind"])

    with pytest.raises(RuntimeError, match="boom"), session_scope(session_factory) as session:
        session.execute(insert(parent).values(id=1, name="ng"))
        raise RuntimeError("boom")

    with session_factory() as check:
        assert check.execute(select(parent.c.name)).scalars().all() == []


def test_session_scope_closes_session(session_factory: sessionmaker[Session]) -> None:
    with session_scope(session_factory) as session:
        session.execute(text("SELECT 1"))
        assert session.in_transaction()

    assert not session.in_transaction()


# --- get_session ----------------------------------------------------------------------------


def _request_with_factory(factory: sessionmaker[Session]) -> Request:
    app = SimpleNamespace(state=SimpleNamespace(session_factory=factory))
    return Request({"type": "http", "app": app})


def test_get_session_yields_session_from_app_state_and_closes(
    session_factory: sessionmaker[Session], test_tables: tuple[Table, Table]
) -> None:
    parent, _ = test_tables
    init_db(session_factory.kw["bind"])
    gen = get_session(_request_with_factory(session_factory))

    session = next(gen)
    assert isinstance(session, Session)
    assert session.get_bind() is session_factory.kw["bind"]
    session.execute(insert(parent).values(id=1, name="uncommitted"))

    with pytest.raises(StopIteration):
        next(gen)

    # close により未コミットの変更は破棄される
    assert not session.in_transaction()
    with session_factory() as check:
        assert check.execute(select(parent.c.name)).scalars().all() == []


def test_session_is_bound_to_file_sqlite(db_session: Session, db_path: Path) -> None:
    assert db_path.is_file()
    assert db_session.execute(text("SELECT 1")).scalar_one() == 1
