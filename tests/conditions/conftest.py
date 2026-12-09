"""条件データ（marine-conditions）のテスト共通部品。

- 非同期テストは anyio の pytest プラグイン（``@pytest.mark.anyio``）で書き、
  バックエンドは asyncio に固定する
- 時計は ``fixed_clock``（``app.core.time.JST`` の固定時刻を返す）を注入する
- DB は ``tmp_path`` 上の一時ファイル SQLite。キャッシュ I/O は ``anyio.to_thread`` で別スレッドから
  行われるため、接続ごとに別 DB になるインメモリ SQLite は使わない。本機能の ORM テーブルは、
  ``init_db`` の前に ``app.conditions.orm`` をインポートすることで ``Base`` に登録される
- 外部 HTTP は respx でモックする。``http_router`` は全テストで自動的に有効になり、登録していない
  URL への httpx の要求は ``AllMockedAssertionError`` になる
  （テストから実ネットワークに出ない。要件 10.4）
"""

from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest
import respx
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.db import build_engine, build_session_factory, init_db
from app.core.time import JST

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# 固定時計の既定時刻（Asia/Tokyo）
FIXED_NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)


@pytest.fixture
def anyio_backend() -> str:
    """anyio の pytest プラグインが使うバックエンド（asyncio に固定。trio は使わない）。"""
    return "asyncio"


@pytest.fixture
def fixed_now() -> datetime:
    """固定時計が返す現在時刻（Asia/Tokyo の aware datetime）。"""
    return FIXED_NOW


@pytest.fixture
def fixed_clock(fixed_now: datetime) -> Callable[[], datetime]:
    """常に ``fixed_now`` を返す時計（``now_jst`` の代わりにサービスへ注入する）。"""
    return lambda: fixed_now


@pytest.fixture
def conditions_engine(tmp_path: Path) -> Iterator[Engine]:
    """一時ファイル SQLite のエンジン（``init_db`` 済み）。

    終了時に dispose してファイルを解放する（Windows で一時ディレクトリを削除できるように）。
    """
    db_file = tmp_path / "conditions" / "test.db"
    engine = build_engine(Settings(database_url=f"sqlite:///{db_file.as_posix()}"))
    init_db(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def conditions_session_factory(conditions_engine: Engine) -> sessionmaker[Session]:
    """``conditions_engine`` のセッションファクトリ（``app.state.session_factory`` 相当）。"""
    return build_session_factory(conditions_engine)


@pytest.fixture(autouse=True)
def http_router() -> Iterator[respx.MockRouter]:
    """httpx をモックするルーター（全テストで有効）。

    ``assert_all_mocked=True`` で未登録の要求を遮断する。登録したルートが呼ばれなかったことは
    失敗にしない（呼び出し回数は各テストで ``route.call_count`` を検証する）。
    """
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as router:
        yield router


@pytest.fixture
def fixtures_dir() -> Path:
    """テスト用フィクスチャファイルのディレクトリ。"""
    return FIXTURES_DIR


@pytest.fixture
def sample_stations_csv() -> Path:
    """サンプルの観測地点マスタ CSV（UTF-8、ヘッダー ``code,name,lat,lon``、10 進度）。"""
    return FIXTURES_DIR / "tide_stations_sample.csv"
