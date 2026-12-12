"""アプリファクトリ（composition root）のテスト（1.8, 8.1, 8.2, 8.5, 8.7, 8.8, 8.9, 8.10）。

テスト用の機能モジュール・テンプレートは ``tmp_path`` 配下に作り、``app/`` には置かない。
DB は ``tmp_path`` 配下の一時ファイル SQLite を使う。
"""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.db import session_scope
from app.core.features import FeatureModule, StaticMount
from app.core.layout import REQUIRED_ATTRIBUTIONS, AttributionEntry, LayoutContext, NavItem
from app.core.logging_config import APP_LOGGER_NAME
from app.core.templating import CORE_TEMPLATES_DIR

HTML_ACCEPT = {"Accept": "text/html,application/xhtml+xml"}
EXTRA_ATTRIBUTION = AttributionEntry("test_source", "テスト用の追加出典", None, None)


# --- テスト用の機能モジュール ---------------------------------------------------------------


@pytest.fixture
def feature_templates(tmp_path: Path) -> Jinja2Templates:
    """共通レイアウト（base.html）を継承するテスト画面を持つテンプレート環境。"""
    tpl_dir = tmp_path / "test_templates"
    (tpl_dir / "testfeat").mkdir(parents=True)
    (tpl_dir / "testfeat" / "page.html").write_text(
        '{% extends "base.html" %}\n'
        "{% block title %}テスト画面{% endblock %}\n"
        '{% block content %}<p class="test-page">テスト画面の本文</p>{% endblock %}\n',
        encoding="utf-8",
    )
    return Jinja2Templates(directory=[CORE_TEMPLATES_DIR, tpl_dir])


def make_page_feature(templates: Jinja2Templates, **kwargs: object) -> FeatureModule:
    router = APIRouter()

    @router.get("/testfeat", response_class=HTMLResponse)
    def page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "testfeat/page.html")

    return FeatureModule(
        name="testfeat",
        routers=(router,),
        nav_items=(NavItem("テスト機能", "/testfeat", 10),),
        attributions=(EXTRA_ATTRIBUTION,),
        **kwargs,  # type: ignore[arg-type]
    )


def recording_hooks(
    calls: list[str], label: str
) -> tuple[Callable[[FastAPI], None], Callable[[FastAPI], object]]:
    """同期フックと非同期フックの組を返す（呼ばれた順に ``calls`` へ記録する）。"""

    def sync_hook(app: FastAPI) -> None:
        assert isinstance(app, FastAPI)
        calls.append(f"{label}:sync")

    async def async_hook(app: FastAPI) -> None:
        assert isinstance(app, FastAPI)
        calls.append(f"{label}:async")

    return sync_hook, async_hook


def dispose(app: FastAPI) -> None:
    app.state.engine.dispose()


# --- 組み立て・アプリ状態 -------------------------------------------------------------------


def test_create_app_sets_state_and_layout(test_settings: Settings) -> None:
    feature = FeatureModule(
        name="a",
        nav_items=(NavItem("B", "/b", 20), NavItem("A", "/a", 10)),
        attributions=(EXTRA_ATTRIBUTION,),
    )
    app = create_app(test_settings, [feature])
    try:
        assert app.state.engine is not None
        assert app.state.session_factory.kw["bind"] is app.state.engine
        layout = app.state.layout
        assert isinstance(layout, LayoutContext)
        assert layout.app_name == test_settings.app_name
        assert [item.label for item in layout.nav_items] == ["A", "B"]
        assert layout.attributions == (*REQUIRED_ATTRIBUTIONS, EXTRA_ATTRIBUTION)
    finally:
        dispose(app)


def test_create_app_rejects_duplicate_feature_names(test_settings: Settings) -> None:
    with pytest.raises(ValueError, match="dup"):
        create_app(test_settings, [FeatureModule(name="dup"), FeatureModule(name="dup")])


def test_create_app_configures_logging_first_and_idempotently(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.core.app_factory as app_factory

    calls: list[str] = []
    original = app_factory.configure_logging

    def spy() -> None:
        calls.append("configure_logging")
        original()

    monkeypatch.setattr(app_factory, "configure_logging", spy)
    first = create_app(test_settings)
    second = create_app(test_settings)
    try:
        assert calls == ["configure_logging", "configure_logging"]
        logger = logging.getLogger(APP_LOGGER_NAME)
        assert logger.level == logging.INFO
        assert len(logger.handlers) == 1
    finally:
        dispose(first)
        dispose(second)


def test_create_app_has_no_auth_middleware(test_settings: Settings) -> None:
    app = create_app(test_settings)
    try:
        assert app.user_middleware == []
    finally:
        dispose(app)


def test_main_module_exposes_default_features_and_app(
    monkeypatch: pytest.MonkeyPatch, db_path: Path
) -> None:
    import importlib

    monkeypatch.setenv("LETSFISHING_DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    import app.main as main

    main = importlib.reload(main)
    try:
        # 既定機能は spots → conditions → comparison の順（後続機能はその後ろに追加する）
        assert [feature.name for feature in main.DEFAULT_FEATURES] == [
            "spots",
            "conditions",
            "comparison",
        ]
        assert isinstance(main.app, FastAPI)
        assert main.app.state.engine.url.database == db_path.as_posix()
    finally:
        dispose(main.app)


# --- HTTP: 共通レイアウト・静的ファイル・トップ・404 -------------------------------------------


def test_feature_page_renders_with_nav_and_attributions(
    test_settings: Settings, feature_templates: Jinja2Templates
) -> None:
    app = create_app(test_settings, [make_page_feature(feature_templates)])
    with TestClient(app) as client:
        response = client.get("/testfeat")

    assert response.status_code == 200
    body = response.text
    assert "テスト画面の本文" in body
    assert test_settings.app_name in body
    assert '<a href="/testfeat" aria-current="page">テスト機能</a>' in body
    for entry in REQUIRED_ATTRIBUTIONS:
        assert entry.text in body
    assert 'href="https://open-meteo.com/"' in body
    assert "CC BY 4.0" in body
    assert EXTRA_ATTRIBUTION.text in body


def test_core_static_is_served(client: TestClient) -> None:
    response = client.get("/static/core/app.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]


def test_feature_static_mount_is_served(test_settings: Settings, tmp_path: Path) -> None:
    static_dir = tmp_path / "feature_static"
    static_dir.mkdir()
    (static_dir / "hello.js").write_text("console.log('hi');", encoding="utf-8")
    feature = FeatureModule(
        name="withstatic",
        static_mounts=(StaticMount("/static/withstatic", static_dir, "withstatic-static"),),
    )
    with TestClient(create_app(test_settings, [feature])) as client:
        response = client.get("/static/withstatic/hello.js")
    assert response.status_code == 200
    assert "console.log" in response.text


def test_root_redirects_to_spots_list(client: TestClient) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/spots"


def test_undefined_path_returns_common_layout_404_for_html(
    test_settings: Settings, feature_templates: Jinja2Templates
) -> None:
    app = create_app(test_settings, [make_page_feature(feature_templates)])
    with TestClient(app) as client:
        response = client.get("/no/such/page", headers=HTML_ACCEPT)

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    body = response.text
    assert "ページが見つかりません" in body
    assert '<a href="/">トップへ戻る</a>' in body
    assert ">テスト機能</a>" in body
    for entry in REQUIRED_ATTRIBUTIONS:
        assert entry.text in body


def test_undefined_path_returns_json_404_for_non_html(client: TestClient) -> None:
    response = client.get("/no/such/page", headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_non_404_http_errors_keep_default_handling(test_settings: Settings) -> None:
    router = APIRouter()

    @router.get("/only-get")
    def only_get() -> dict[str, str]:
        return {"ok": "yes"}

    app = create_app(test_settings, [FeatureModule(name="m", routers=(router,))])
    with TestClient(app) as client:
        response = client.post("/only-get", headers=HTML_ACCEPT)
    assert response.status_code == 405
    assert response.json() == {"detail": "Method Not Allowed"}


# --- lifespan: DB 初期化・起動/終了フック -----------------------------------------------------


def test_startup_creates_database_file_when_missing(test_settings: Settings, db_path: Path) -> None:
    assert not db_path.parent.exists()
    with TestClient(create_app(test_settings)) as client:
        assert db_path.is_file()
        assert client.get("/static/core/app.css").status_code == 200


def test_startup_hooks_run_in_feature_order_after_init_db(
    test_settings: Settings, db_path: Path
) -> None:
    calls: list[str] = []
    a_sync, a_async = recording_hooks(calls, "a")
    b_sync, b_async = recording_hooks(calls, "b")

    def uses_session_factory(app: FastAPI) -> None:
        assert db_path.is_file()  # init_db の後に呼ばれる
        with session_scope(app.state.session_factory) as session:
            value = session.execute(text("SELECT 1")).scalar_one()
        calls.append(f"session:{value}")

    features = [
        FeatureModule(name="a", startup_hooks=(uses_session_factory, a_sync, a_async)),
        FeatureModule(name="b", startup_hooks=(b_async, b_sync)),
    ]
    with TestClient(create_app(test_settings, features)):
        assert calls == ["session:1", "a:sync", "a:async", "b:async", "b:sync"]


def test_shutdown_hooks_run_in_reverse_feature_order_and_continue_on_failure(
    test_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    calls: list[str] = []
    a_sync, a_async = recording_hooks(calls, "a")
    c_sync, c_async = recording_hooks(calls, "c")

    def failing(app: FastAPI) -> None:
        calls.append("b:fail")
        raise RuntimeError("shutdown boom")

    async def failing_async(app: FastAPI) -> None:
        calls.append("b:fail-async")
        raise RuntimeError("async shutdown boom")

    features = [
        FeatureModule(name="a", shutdown_hooks=(a_sync, a_async)),
        FeatureModule(name="b", shutdown_hooks=(failing, failing_async)),
        FeatureModule(name="c", shutdown_hooks=(c_async, c_sync)),
    ]
    with (
        caplog.at_level(logging.ERROR, logger=APP_LOGGER_NAME),
        TestClient(create_app(test_settings, features)),
    ):
        assert calls == []

    assert calls == ["c:async", "c:sync", "b:fail", "b:fail-async", "a:sync", "a:async"]
    messages = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(messages) == 2
    assert all(r.name.startswith(f"{APP_LOGGER_NAME}.") for r in messages)
    assert all(r.exc_info is not None for r in messages)
    assert "b" in messages[0].getMessage()


def test_startup_failure_runs_completed_features_shutdown_in_reverse_and_reraises(
    test_settings: Settings,
) -> None:
    calls: list[str] = []
    a_sync, a_async = recording_hooks(calls, "a-shutdown")
    b_sync, _ = recording_hooks(calls, "b-shutdown")
    c_sync, _ = recording_hooks(calls, "c-shutdown")
    d_sync, _ = recording_hooks(calls, "d-shutdown")

    def ok_startup(label: str) -> Callable[[FastAPI], None]:
        def hook(app: FastAPI) -> None:
            calls.append(f"{label}:startup")

        return hook

    async def failing_startup(app: FastAPI) -> None:
        calls.append("c:startup-fail")
        raise RuntimeError("startup boom")

    features = [
        FeatureModule(name="a", startup_hooks=(ok_startup("a"),), shutdown_hooks=(a_sync, a_async)),
        FeatureModule(name="b", startup_hooks=(ok_startup("b"),), shutdown_hooks=(b_sync,)),
        # c は1つ目の起動フックが完了しても2つ目で失敗するため「完了済み」ではない
        FeatureModule(
            name="c",
            startup_hooks=(ok_startup("c"), failing_startup),
            shutdown_hooks=(c_sync,),
        ),
        FeatureModule(name="d", startup_hooks=(ok_startup("d"),), shutdown_hooks=(d_sync,)),
    ]

    with (
        pytest.raises(RuntimeError, match="startup boom"),
        TestClient(create_app(test_settings, features)),
    ):
        pass

    assert calls == [
        "a:startup",
        "b:startup",
        "c:startup",
        "c:startup-fail",
        "b-shutdown:sync",
        "a-shutdown:sync",
        "a-shutdown:async",
    ]


def test_startup_failure_rollback_continues_when_shutdown_hook_fails(
    test_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    calls: list[str] = []

    def failing_shutdown(app: FastAPI) -> None:
        calls.append("b:shutdown-fail")
        raise RuntimeError("shutdown boom")

    def a_shutdown(app: FastAPI) -> None:
        calls.append("a:shutdown")

    def failing_startup(app: FastAPI) -> None:
        raise RuntimeError("startup boom")

    features = [
        FeatureModule(name="a", shutdown_hooks=(a_shutdown,)),
        FeatureModule(name="b", shutdown_hooks=(failing_shutdown,)),
        FeatureModule(name="c", startup_hooks=(failing_startup,)),
    ]
    with (
        caplog.at_level(logging.ERROR, logger=APP_LOGGER_NAME),
        pytest.raises(RuntimeError, match="startup boom"),
        TestClient(create_app(test_settings, features)),
    ):
        pass

    assert calls == ["b:shutdown-fail", "a:shutdown"]
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("startup" in r.getMessage() and "c" in r.getMessage() for r in errors)
    assert any("shutdown" in r.getMessage() and "b" in r.getMessage() for r in errors)


def test_data_persists_across_app_recreation(test_settings: Settings) -> None:
    def create_and_insert(app: FastAPI) -> None:
        with session_scope(app.state.session_factory) as session:
            session.execute(text("CREATE TABLE IF NOT EXISTS t_persist (v TEXT)"))
            session.execute(text("INSERT INTO t_persist (v) VALUES ('kept')"))

    seen: list[str] = []

    def read_back(app: FastAPI) -> None:
        with session_scope(app.state.session_factory) as session:
            seen.extend(session.execute(text("SELECT v FROM t_persist")).scalars())

    with TestClient(
        create_app(test_settings, [FeatureModule("w", startup_hooks=(create_and_insert,))])
    ):
        pass
    with TestClient(create_app(test_settings, [FeatureModule("r", startup_hooks=(read_back,))])):
        pass

    assert seen == ["kept"]
