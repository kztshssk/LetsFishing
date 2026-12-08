"""全テスト共通のフィクスチャ。

DB は ``tmp_path`` 配下の一時ファイル SQLite を使う。インメモリ SQLite（``sqlite://``）は
スレッド間で共有されず、TestClient のワーカースレッドから別 DB に見えるため使わない。
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.db import build_engine, build_session_factory, init_db


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """テスト用 SQLite ファイルのパス（ファイル自体は ``init_db`` が作る）。"""
    return tmp_path / "data" / "test.db"


@pytest.fixture
def test_settings(db_path: Path) -> Settings:
    """一時ファイル SQLite を指す設定。"""
    return Settings(database_url=f"sqlite:///{db_path.as_posix()}")


@pytest.fixture
def db_engine(test_settings: Settings) -> Iterator[Engine]:
    """一時ファイル SQLite のエンジン（``init_db`` 済み）。"""
    engine = build_engine(test_settings)
    init_db(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    return build_session_factory(db_engine)


@pytest.fixture
def db_session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """テスト本体で使う Session。終了時に close する。"""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
