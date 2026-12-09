"""釣り場機能モジュール（SPOTS_FEATURE）と composition root への組み込みのテスト（8.5, 8.7, 8.10）。

既定構成（``app.main.DEFAULT_FEATURES``）で組み立てたアプリが、DB ファイルのない状態から起動して
トップページから釣り場0件の一覧画面に到達し、ナビに「釣り場」が出て、地図スクリプトが配信される
ことを確認する。DB は ``tmp_path`` 配下の一時ファイル SQLite を使う。
"""

import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.db import Base
from app.core.layout import REQUIRED_ATTRIBUTIONS, NavItem

SPOTS_STATIC_DIR = Path(__file__).resolve().parents[2] / "app" / "spots" / "static"
EMPTY_STATE = "釣り場はまだ登録されていません。"


@pytest.fixture
def default_app(test_settings: Settings) -> Iterator[FastAPI]:
    """``app.main.DEFAULT_FEATURES`` で組み立てたアプリ（DB は一時ファイル）。"""
    from app.main import DEFAULT_FEATURES

    app = create_app(test_settings, DEFAULT_FEATURES)
    try:
        yield app
    finally:
        app.state.engine.dispose()


def test_spots_feature_bundles_router_static_and_nav() -> None:
    from app.spots.feature import SPOTS_FEATURE
    from app.spots.router import router

    assert SPOTS_FEATURE.name == "spots"
    assert SPOTS_FEATURE.routers == (router,)
    assert len(SPOTS_FEATURE.static_mounts) == 1
    mount = SPOTS_FEATURE.static_mounts[0]
    assert mount.url_path == "/static/spots"
    assert mount.name == "spots-static"
    assert Path(mount.directory).resolve() == SPOTS_STATIC_DIR
    assert (Path(mount.directory) / "spot_map.js").is_file()
    assert SPOTS_FEATURE.nav_items == (NavItem("釣り場", "/spots", 10),)


def test_spots_feature_module_registers_spots_table() -> None:
    import app.spots.feature  # noqa: F401  (import でテーブルが登録されること)

    assert "spots" in Base.metadata.tables


def test_default_features_start_with_spots_feature() -> None:
    from app.main import DEFAULT_FEATURES
    from app.spots.feature import SPOTS_FEATURE

    assert DEFAULT_FEATURES[0] is SPOTS_FEATURE


def test_default_app_starts_without_db_file_and_top_reaches_empty_list(
    default_app: FastAPI, db_path: Path
) -> None:
    assert not db_path.exists()
    with TestClient(default_app) as client:
        assert db_path.is_file()
        assert "spots" in inspect(default_app.state.engine).get_table_names()

        response = client.get("/")

    assert response.status_code == 200
    assert response.url.path == "/spots"
    assert [r.status_code for r in response.history] == [307]
    body = response.text
    assert EMPTY_STATE in body
    assert '<a href="/spots/new">新しい釣り場を登録</a>' in body
    assert '<a href="/spots" aria-current="page">釣り場</a>' in body
    assert '<script src="/static/spots/spot_map.js"></script>' in body
    for entry in REQUIRED_ATTRIBUTIONS:
        assert entry.text in body


def test_default_app_serves_spot_map_script(default_app: FastAPI) -> None:
    with TestClient(default_app) as client:
        response = client.get("/static/spots/spot_map.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "SpotMap" in response.text


def test_default_app_new_form_shows_spots_nav(default_app: FastAPI) -> None:
    with TestClient(default_app) as client:
        response = client.get("/spots/new")
    assert response.status_code == 200
    assert ">釣り場</a>" in response.text


def test_main_app_top_page_reaches_spot_list(
    monkeypatch: pytest.MonkeyPatch, db_path: Path
) -> None:
    """``app.main.app``（uvicorn の起動対象）そのものが釣り場0件の一覧を表示する。"""
    monkeypatch.setenv("LETSFISHING_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    import app.main as main

    main = importlib.reload(main)
    try:
        assert not db_path.exists()
        with TestClient(main.app) as client:
            response = client.get("/")
        assert response.status_code == 200
        assert response.url.path == "/spots"
        assert EMPTY_STATE in response.text
        assert ">釣り場</a>" in response.text
    finally:
        main.app.state.engine.dispose()
