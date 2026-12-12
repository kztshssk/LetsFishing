"""比較画面の HTTP テスト（TestClient）。

4.1 の対象: 比較画面の枠（GET /compare）と機能モジュール（COMPARISON_FEATURE）。
要件 1.5, 2.7, 2.8, 6.1, 11.1。アプリは ``comparison_client``（釣り場機能＋比較機能、
時計・設定・条件データサービスを差し替え済み）を使う。固定時計の今日は 2026-12-09（水）。
"""

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.comparison.config import CONFIG_PATH_ENV, ComparisonConfigError, get_comparison_config
from app.comparison.feature import (
    COMPARISON_FEATURE,
    COMPARISON_STATIC_DIR,
    validate_config_on_startup,
)
from app.comparison.router import get_clock, router
from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.layout import REQUIRED_ATTRIBUTIONS, NavItem
from app.core.time import JST, now_jst
from app.spots import service as spot_service

REFERENCE_NOTE = (
    "スコアは条件から機械的に算出した参考値です。根拠を確認し、最終判断はご自身で行ってください"
)
INVALID_NOTICE = "指定された日付（または表示設定）が無効だったため既定の表示にしています"
LOADING_TEXT = "一覧を読み込んでいます…"


def _controls(html: str) -> str:
    match = re.search(r'<nav id="comparison-controls".*?</nav>', html, re.S)
    assert match is not None
    return match.group(0)


def _links(html: str) -> list[dict[str, Any]]:
    """切り替え UI のリンクを属性の辞書にする（``text`` は表示文字列）。"""
    links: list[dict[str, Any]] = []
    for attrs, inner in re.findall(r"<a ([^>]*)>(.*?)</a>", _controls(html), re.S):
        link: dict[str, Any] = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        link["text"] = re.sub(r"<[^>]+>", " ", inner).split()
        links.append(link)
    return links


def _selected(html: str) -> list[list[str]]:
    return [link["text"] for link in _links(html) if link.get("aria-current") == "true"]


def _grid_area(html: str) -> str:
    match = re.search(r'<div id="comparison-grid"[^>]*>', html)
    assert match is not None
    return match.group(0)


# --- 機能モジュール ---------------------------------------------------------------


def test_feature_bundles_router_static_nav_and_startup_hook() -> None:
    assert COMPARISON_FEATURE.name == "comparison"
    assert COMPARISON_FEATURE.routers == (router,)
    assert len(COMPARISON_FEATURE.static_mounts) == 1
    mount = COMPARISON_FEATURE.static_mounts[0]
    assert mount.url_path == "/static/comparison"
    assert mount.name == "comparison-static"
    assert Path(mount.directory) == COMPARISON_STATIC_DIR
    assert (COMPARISON_STATIC_DIR / "comparison.css").is_file()
    assert COMPARISON_FEATURE.nav_items == (NavItem("比較", "/compare", 20),)
    assert COMPARISON_FEATURE.startup_hooks == (validate_config_on_startup,)
    assert COMPARISON_FEATURE.shutdown_hooks == ()
    assert COMPARISON_FEATURE.attributions == ()


def test_router_has_only_get_routes() -> None:
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes
    assert all(route.methods == {"GET"} for route in routes)


def test_default_clock_is_core_jst_now() -> None:
    assert get_clock() is now_jst


def test_startup_hook_validates_config_and_ignores_app(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, clear_comparison_config_cache: None
) -> None:
    assert validate_config_on_startup(FastAPI()) is None

    broken = tmp_path / "broken.toml"
    broken.write_text("[scoring\n", encoding="utf-8")
    monkeypatch.setenv(CONFIG_PATH_ENV, str(broken))
    get_comparison_config.cache_clear()
    with pytest.raises(ComparisonConfigError):
        validate_config_on_startup(FastAPI())


def test_app_startup_fails_with_invalid_config(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    clear_comparison_config_cache: None,
) -> None:
    broken = tmp_path / "broken.toml"
    broken.write_text("[display]\nmax_spots = 0\n", encoding="utf-8")
    monkeypatch.setenv(CONFIG_PATH_ENV, str(broken))
    app = create_app(test_settings, [COMPARISON_FEATURE])
    try:
        with pytest.raises(ComparisonConfigError), TestClient(app):
            pass
    finally:
        app.state.engine.dispose()


def test_static_css_is_served(comparison_client: TestClient) -> None:
    response = comparison_client.get("/static/comparison/comparison.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]


# --- 枠（GET /compare） -----------------------------------------------------------


def test_page_renders_frame_without_reading_spots_or_conditions(
    comparison_client: TestClient, fake_conditions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("枠の描画で釣り場を読んではならない")

    monkeypatch.setattr(spot_service, "list_comparison_targets", forbidden)
    monkeypatch.setattr(spot_service, "get_spot", forbidden)

    response = comparison_client.get("/compare")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert fake_conditions.call_count == 0
    html = response.text
    # 共通レイアウトを継承する（ナビの「比較」が現在のページ、必須出典 3 件）
    assert '<a href="/compare" aria-current="page">比較</a>' in html
    assert '<a href="/spots">釣り場</a>' in html
    for entry in REQUIRED_ATTRIBUTIONS:
        assert entry.text in html
    assert '<link rel="stylesheet" href="/static/comparison/comparison.css">' in html
    # 参考値の注記（6.1）
    assert REFERENCE_NOTE in html
    # 一覧領域は読み込み中を表示し、正規化済みクエリで一覧を遅延読み込みする（11.1）
    grid = _grid_area(html)
    assert 'hx-get="/compare/grid?date=2026-12-10&amp;step=3&amp;range=day"' in grid
    assert 'hx-trigger="load"' in grid
    assert 'hx-indicator="#comparison-loading"' in grid
    assert LOADING_TEXT in html
    assert 'id="comparison-loading"' in html
    # 詳細パネル
    assert 'id="comparison-detail"' in html
    # 指定が正しいときは通知を出さない
    assert INVALID_NOTICE not in html


def test_page_controls_offer_four_dates_steps_and_ranges(comparison_client: TestClient) -> None:
    html = comparison_client.get("/compare").text
    texts = [link["text"] for link in _links(html)]
    assert texts == [
        ["今日", "12/9（水）"],
        ["明日", "12/10（木）"],
        ["2日後", "12/11（金）"],
        ["3日後", "12/12（土）"],
        ["1", "時間ごと"],
        ["3", "時間ごと"],
        ["終日"],
        ["日中"],
    ]
    # 既定の選択: 翌日・3 時間・日中（2.2）
    assert _selected(html) == [["明日", "12/10（木）"], ["3", "時間ごと"], ["日中"]]


def test_control_links_work_without_js_and_update_only_the_grid(
    comparison_client: TestClient,
) -> None:
    links = _links(comparison_client.get("/compare").text)
    expected_queries = [
        "date=2026-12-09&amp;step=3&amp;range=day",
        "date=2026-12-10&amp;step=3&amp;range=day",
        "date=2026-12-11&amp;step=3&amp;range=day",
        "date=2026-12-12&amp;step=3&amp;range=day",
        "date=2026-12-10&amp;step=1&amp;range=day",
        "date=2026-12-10&amp;step=3&amp;range=day",
        "date=2026-12-10&amp;step=3&amp;range=all",
        "date=2026-12-10&amp;step=3&amp;range=day",
    ]
    assert len(links) == len(expected_queries)
    for link, query in zip(links, expected_queries, strict=True):
        assert link["href"] == f"/compare?{query}"
        assert link["hx-get"] == f"/compare/grid?{query}"
        assert link["hx-push-url"] == f"/compare?{query}"
        assert link["hx-target"] == "#comparison-grid"


def test_page_reflects_selection_from_url(comparison_client: TestClient) -> None:
    """選択内容を含む URL を開くと、その選択で一覧を読み込む（2.8）。"""
    response = comparison_client.get("/compare?date=2026-12-12&step=1&range=all")
    assert response.status_code == 200
    html = response.text
    assert 'hx-get="/compare/grid?date=2026-12-12&amp;step=1&amp;range=all"' in _grid_area(html)
    assert _selected(html) == [["3日後", "12/12（土）"], ["1", "時間ごと"], ["終日"]]
    # 他の選択を保ったまま 1 項目だけ変えるリンク
    links = {tuple(link["text"]): link for link in _links(html)}
    assert (
        links[("今日", "12/9（水）")]["href"] == "/compare?date=2026-12-09&amp;step=1&amp;range=all"
    )
    assert links[("日中",)]["href"] == "/compare?date=2026-12-12&amp;step=1&amp;range=day"
    assert INVALID_NOTICE not in html


def test_page_normalizes_invalid_query_and_notifies(comparison_client: TestClient) -> None:
    response = comparison_client.get("/compare?date=2026-12-13&step=2&range=night")
    assert response.status_code == 200
    html = response.text
    assert 'hx-get="/compare/grid?date=2026-12-10&amp;step=3&amp;range=day"' in _grid_area(html)
    assert _selected(html) == [["明日", "12/10（木）"], ["3", "時間ごと"], ["日中"]]
    assert INVALID_NOTICE in html


def test_page_today_follows_the_clock(
    comparison_client: TestClient, set_now: Callable[..., None]
) -> None:
    """「今日」は要求ごとに時計から求める（午前 0 時をまたぐと日付タブも進む）。"""
    set_now(datetime(2026, 12, 10, 0, 5, tzinfo=JST))
    html = comparison_client.get("/compare").text
    assert [link["text"] for link in _links(html)][0] == ["今日", "12/10（木）"]
    assert 'hx-get="/compare/grid?date=2026-12-11&amp;step=3&amp;range=day"' in _grid_area(html)
