"""全機能共通の DB 基盤（SQLAlchemy 2.x 同期 / SQLite ファイル）。

- ``Base``: 全機能の ORM クラスが継承する唯一の宣言ベース。テーブルは ``Base.metadata`` に集約する
- ``TZDateTime``: aware datetime を UTC（naive）で保存し、Asia/Tokyo aware で読み出す
- ``build_engine`` / ``build_session_factory``: アプリごとに1つ作り ``app.state`` に置く
  （モジュールグローバルにしないことで、テストごとに別 DB を使える）
- ``init_db``: 保存先ディレクトリを作成し、登録済みの全テーブルを作成する（冪等）
- ``get_session``: リクエスト単位の Session を返す FastAPI 依存関数
- ``session_scope``: リクエスト外（起動フック等）用のトランザクション付き Session
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from sqlalchemy import DateTime, Engine, create_engine, event, make_url
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import Settings
from app.core.time import JST, ensure_aware


class Base(DeclarativeBase):
    """全機能共通の宣言ベース。"""


class TZDateTime(TypeDecorator[datetime]):
    """aware datetime を UTC で保存し、Asia/Tokyo aware で読み出す日時型。

    naive datetime の保存は ``ValueError``（SQLAlchemy の ``StatementError`` に包まれて送出）。
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return ensure_aware(value).astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).astimezone(JST)


def _enable_sqlite_foreign_keys(dbapi_connection: Any, connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def build_engine(settings: Settings) -> Engine:
    """設定の ``database_url`` からエンジンを作る。

    SQLite では接続ごとに ``PRAGMA foreign_keys=ON`` を実行し、``check_same_thread=False`` にする。
    """
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """エンジンに束縛したセッションファクトリを作る。"""
    return sessionmaker(bind=engine)


def init_db(engine: Engine) -> None:
    """保存先ディレクトリを作成し、``Base.metadata`` の全テーブルを作成する。

    冪等であり、既存のテーブル・データは変更しない。呼び出し時点で各機能の ORM モジュールが
    import 済みである必要がある（各機能の ``feature.py`` が保証する）。
    """
    if engine.url.get_backend_name() == "sqlite":
        database = engine.url.database
        if database and database != ":memory:" and not database.startswith("file:"):
            Path(database).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)


def get_session(request: Request) -> Iterator[Session]:
    """FastAPI 依存関数。``request.app.state.session_factory`` からリクエスト単位の Session を
    生成し、終了時に close する（commit は呼び出し側の責務）。"""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """リクエスト外（起動フック等）用。正常終了で commit、例外で rollback、最後に close。"""
    session = session_factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
