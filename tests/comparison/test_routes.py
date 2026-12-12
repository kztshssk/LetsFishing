"""比較画面の HTTP テスト（TestClient）。

4.1 の対象: 比較画面の枠（GET /compare）と機能モジュール（COMPARISON_FEATURE）。
要件 1.5, 2.7, 2.8, 6.1, 11.1。
4.2 の対象: 一覧の部分 HTML（GET /compare/grid）と一覧の外枠。要件 1.1, 1.3, 1.4, 2.3〜2.5,
2.7, 2.9, 4.5, 10.1, 11.3。
4.3 の対象: 釣り場の行とセルの表示、比較画面のスタイル。
4.4 の対象: セル詳細の部分 HTML（GET /compare/detail）。要件 3.6, 4.1, 6.1, 6.3, 6.4。
アプリは ``comparison_client``（釣り場機能＋比較機能、時計・設定・条件データサービスを
差し替え済み）を使う。固定時計の今日は 2026-12-09（水）。
"""

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.comparison.config import (
    CONFIG_PATH_ENV,
    ComparisonConfig,
    ComparisonConfigError,
    get_comparison_config,
)
from app.comparison.feature import (
    COMPARISON_FEATURE,
    COMPARISON_STATIC_DIR,
    validate_config_on_startup,
)
from app.comparison.fetcher import FETCH_FAILED_MESSAGE
from app.comparison.grid_builder import build_detail
from app.comparison.router import DETAIL_PATH, get_clock, router
from app.comparison.view_models import DetailView
from app.conditions.models import SourceKind
from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.db import session_scope
from app.core.layout import REQUIRED_ATTRIBUTIONS, NavItem
from app.core.time import JST, now_jst
from app.spots import service as spot_service
from app.spots.models import SpotDTO, SpotType
from app.spots.schemas import SpotInput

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


# --- 一覧（GET /compare/grid） ----------------------------------------------------

GRID_URL = "/compare/grid"
EMPTY_MESSAGE = "比較対象の釣り場がありません"


def _add_spot(app: FastAPI, name: str, **overrides: Any) -> SpotDTO:
    """一時 DB に釣り場を登録する（既定は比較対象）。座標は名前ごとに変える。"""
    index = sum(ord(ch) for ch in name) % 50
    values: dict[str, Any] = {
        "name": name,
        "lat": round(35.0 + index * 0.01, 4),
        "lon": round(139.5 + index * 0.01, 4),
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "is_comparison_target": True,
    }
    values.update(overrides)
    with session_scope(app.state.session_factory) as session:
        return spot_service.create_spot(session, SpotInput(**values))


def _row_names(html: str) -> list[str]:
    return re.findall(r'<span class="comparison-spot-name">([^<]*)</span>', html)


def _hour_headers(html: str) -> list[str]:
    return re.findall(r'<th scope="col" class="comparison-hour">([^<]*)</th>', html)


def _notice(html: str) -> str:
    match = re.search(r'<div id="comparison-query-notice"[^>]*>.*?</div>', html, re.S)
    assert match is not None
    return match.group(0)


def _attribution_section(html: str) -> str:
    match = re.search(r'<section class="comparison-attributions".*?</section>', html, re.S)
    assert match is not None
    return match.group(0)


def test_grid_lists_only_comparison_targets_in_name_order(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """比較対象だけが名前順に 1 行ずつ並び、釣り場ごとの要求は 1 回（1.1, 11.3）。"""
    harbor = _add_spot(comparison_app, "B港", spot_type=SpotType.ROCKY)
    _add_spot(comparison_app, "C浜", is_comparison_target=False)
    breakwater = _add_spot(comparison_app, "A堤防")

    response = comparison_client.get(f"{GRID_URL}?date=2026-12-10&step=3&range=day")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert _row_names(html) == ["A堤防", "B港"]
    assert "C浜" not in html
    types = re.findall(r'<span class="comparison-spot-type">([^<]*)</span>', html)
    assert types == ["堤防", "磯"]
    assert EMPTY_MESSAGE not in html
    # 1 表示で釣り場ごとに 1 回、期間は今日〜3 日後（11.3）
    assert fake_conditions.call_count == 2
    for spot in (breakwater, harbor):
        calls = fake_conditions.calls_for(spot)
        assert len(calls) == 1
        assert calls[0].start_date.isoformat() == "2026-12-09"
        assert calls[0].end_date.isoformat() == "2026-12-12"


def test_grid_switching_date_keeps_the_same_request_window(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """日付を切り替えても要求期間は同じ窓（11.3）。"""
    _add_spot(comparison_app, "A堤防")
    for day in ("2026-12-09", "2026-12-12"):
        assert comparison_client.get(f"{GRID_URL}?date={day}").status_code == 200
    windows = {(c.start_date.isoformat(), c.end_date.isoformat()) for c in fake_conditions.calls}
    assert fake_conditions.call_count == 2
    assert windows == {("2026-12-09", "2026-12-12")}


def test_grid_without_targets_shows_empty_state_and_does_not_request_conditions(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """比較対象 0 件なら空状態と釣り場一覧へのリンク、条件データは要求しない（1.3）。"""
    _add_spot(comparison_app, "C浜", is_comparison_target=False)

    response = comparison_client.get(GRID_URL)

    assert response.status_code == 200
    html = response.text
    assert EMPTY_MESSAGE in html
    assert '<a href="/spots">釣り場一覧へ</a>' in html
    assert "<table" not in html
    assert "comparison-hidden-count" not in html
    assert "comparison-attributions" not in html
    assert fake_conditions.call_count == 0


def test_grid_limits_rows_and_shows_hidden_count(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    comparison_config: Any,
    fake_conditions: Any,
) -> None:
    """表示上限を超えたら上限までの釣り場だけを表示し、非表示の件数を示す（1.4）。"""
    limited = comparison_config.model_copy(
        update={"display": comparison_config.display.model_copy(update={"max_spots": 2})}
    )
    comparison_app.dependency_overrides[get_comparison_config] = lambda: limited
    spots = [_add_spot(comparison_app, name) for name in ("D岬", "A堤防", "C浜", "B港")]

    html = comparison_client.get(GRID_URL).text

    assert _row_names(html) == ["A堤防", "B港"]
    assert "ほかに 2 件の比較対象の釣り場を表示していません" in html
    # 表示しない釣り場の条件データは要求しない
    assert fake_conditions.call_count == 2
    assert {spot.name for spot in spots if fake_conditions.calls_for(spot)} == {"A堤防", "B港"}


def test_grid_within_limit_has_no_hidden_count(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    _add_spot(comparison_app, "A堤防")
    assert "comparison-hidden-count" not in comparison_client.get(GRID_URL).text


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", [4, 7, 10, 13, 16, 19]),
        ("?step=1&range=day", list(range(4, 20))),
        ("?step=3&range=all", list(range(0, 24, 3))),
        ("?step=1&range=all", list(range(24))),
    ],
)
def test_grid_column_headers_follow_step_and_range(
    comparison_app: FastAPI, comparison_client: TestClient, query: str, expected: list[int]
) -> None:
    """列の時刻の見出しは左から時刻順で、表示間隔・表示範囲に従う（2.3, 2.4, 2.5）。"""
    _add_spot(comparison_app, "A堤防")
    html = comparison_client.get(f"{GRID_URL}{query}").text
    assert _hour_headers(html) == [f"{hour}時" for hour in expected]
    # 行のセルは列の時刻と同じ数・順序
    assert re.findall(r'class="comparison-cell" data-hour="(\d+)"', html) == [
        str(hour) for hour in expected
    ]


def test_grid_includes_controls_out_of_band_with_the_selection(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """切り替え UI を帯域外更新で同梱し、選択状態を反映する（2.7）。"""
    _add_spot(comparison_app, "A堤防")
    html = comparison_client.get(f"{GRID_URL}?date=2026-12-12&step=1&range=all").text

    assert 'hx-swap-oob="true"' in _controls(html).split(">", 1)[0]
    assert _selected(html) == [["3日後", "12/12（土）"], ["1", "時間ごと"], ["終日"]]
    links = {tuple(link["text"]): link for link in _links(html)}
    today_link = links[("今日", "12/9（水）")]
    assert today_link["hx-get"] == "/compare/grid?date=2026-12-09&amp;step=1&amp;range=all"
    assert today_link["hx-push-url"] == "/compare?date=2026-12-09&amp;step=1&amp;range=all"
    assert today_link["hx-target"] == "#comparison-grid"


def test_grid_empty_state_also_includes_out_of_band_controls(
    comparison_client: TestClient,
) -> None:
    html = comparison_client.get(f"{GRID_URL}?date=2026-12-09").text
    assert EMPTY_MESSAGE in html
    assert 'hx-swap-oob="true"' in _controls(html).split(">", 1)[0]
    assert _selected(html)[0] == ["今日", "12/9（水）"]


def test_grid_with_valid_query_clears_the_notice_out_of_band(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """有効な指定なら、枠の通知欄を帯域外更新で空にする（前の通知を残さない、2.9）。"""
    _add_spot(comparison_app, "A堤防")
    html = comparison_client.get(f"{GRID_URL}?date=2026-12-10&step=3&range=day").text
    notice = _notice(html)
    assert 'hx-swap-oob="true"' in notice
    assert INVALID_NOTICE not in html
    assert "<p>" not in notice


@pytest.mark.parametrize(
    ("query", "selected"),
    [
        (
            "?date=2026-12-13&step=2&range=night",
            [["明日", "12/10（木）"], ["3", "時間ごと"], ["日中"]],
        ),
        ("?date=", [["明日", "12/10（木）"], ["3", "時間ごと"], ["日中"]]),
        ("?date=2026-12-08&step=1", [["明日", "12/10（木）"], ["1", "時間ごと"], ["日中"]]),
        ("?date=2026-12-12&range=x", [["3日後", "12/12（土）"], ["3", "時間ごと"], ["日中"]]),
    ],
)
def test_grid_with_invalid_query_uses_defaults_and_notifies_out_of_band(
    comparison_app: FastAPI, comparison_client: TestClient, query: str, selected: list[list[str]]
) -> None:
    """不正な項目だけを既定値に置き換えて一覧を表示し、通知を帯域外更新で出す（2.9）。"""
    _add_spot(comparison_app, "A堤防")
    response = comparison_client.get(f"{GRID_URL}{query}")
    assert response.status_code == 200
    html = response.text
    notice = _notice(html)
    assert 'hx-swap-oob="true"' in notice
    assert INVALID_NOTICE in notice
    assert _row_names(html) == ["A堤防"]
    assert _selected(html) == selected


def test_grid_keeps_the_frame_notice_on_the_first_load(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """枠の指定が無効だったときは、正規化済みクエリでの最初の読み込みでも通知を消さない（2.9）。"""
    _add_spot(comparison_app, "A堤防")
    grid_area = _grid_area(comparison_client.get("/compare?date=2026-12-13").text)
    assert 'hx-get="/compare/grid?date=2026-12-10&amp;step=3&amp;range=day"' in grid_area
    assert """hx-vals='{"notice": "invalid"}'""" in grid_area
    assert 'hx-disinherit="hx-vals"' in grid_area
    assert "hx-vals" not in _grid_area(comparison_client.get("/compare").text)

    html = comparison_client.get(f"{GRID_URL}?date=2026-12-10&step=3&range=day&notice=invalid").text
    assert INVALID_NOTICE in _notice(html)
    html = comparison_client.get(f"{GRID_URL}?date=2026-12-10&step=3&range=day&notice=x").text
    assert INVALID_NOTICE not in html


def test_grid_shows_deduplicated_attributions_below_the_table(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """表の下に、表示している条件データの出典を重複なく表示する（10.1）。"""
    _add_spot(comparison_app, "A堤防")
    _add_spot(comparison_app, "B港")
    html = comparison_client.get(GRID_URL).text

    section = _attribution_section(html)
    assert html.index("</table>") < html.index(section)
    assert "この表のデータ出典" in section
    assert re.findall(r'data-provider="([^"]+)"', section) == ["open_meteo", "jma"]
    for entry in REQUIRED_ATTRIBUTIONS:
        if entry.key in ("open_meteo", "jma"):
            assert section.count(entry.text) == 1
            assert f'href="{entry.url}"' in section
            assert entry.license_note is not None
            assert entry.license_note in section
    # 地図の出典（osm）は条件データの出典ではない
    osm = next(entry for entry in REQUIRED_ATTRIBUTIONS if entry.key == "osm")
    assert osm.text not in section


def test_grid_failed_spot_does_not_break_other_rows(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """1 釣り場の取得失敗はその行だけにとどまり、出典は成功した釣り場から集める。"""
    failing = _add_spot(comparison_app, "A堤防")
    _add_spot(comparison_app, "B港")
    fake_conditions.set_result(failing, RuntimeError("boom"))

    response = comparison_client.get(GRID_URL)

    assert response.status_code == 200
    html = response.text
    assert _row_names(html) == ["A堤防", "B港"]
    assert html.count(FETCH_FAILED_MESSAGE) == 1
    assert "comparison-attributions" in html


def test_grid_returns_500_partial_when_reading_spots_fails(
    comparison_client: TestClient, fake_conditions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """釣り場の読み取りに失敗したら 500 の部分 HTML を返し、条件データは要求しない。"""

    def broken(*args: object, **kwargs: object) -> None:
        raise OperationalError("SELECT spots", {}, Exception("database is locked"))

    monkeypatch.setattr(spot_service, "list_comparison_targets", broken)

    response = comparison_client.get(GRID_URL)

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "一覧を読み込めませんでした" in html
    assert "<html" not in html  # 部分 HTML（共通レイアウトを含まない）
    assert fake_conditions.call_count == 0


def test_grid_reads_spots_in_a_worker_thread(
    comparison_app: FastAPI, comparison_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同期の釣り場の読み取りはイベントループ上で実行しない（スレッドに逃がす）。"""
    _add_spot(comparison_app, "A堤防")
    original = spot_service.list_comparison_targets
    on_event_loop: list[bool] = []

    def spy(session: Any) -> list[SpotDTO]:
        try:
            asyncio.get_running_loop()
            on_event_loop.append(True)
        except RuntimeError:
            on_event_loop.append(False)
        return original(session)

    monkeypatch.setattr(spot_service, "list_comparison_targets", spy)
    assert comparison_client.get(GRID_URL).status_code == 200
    assert on_event_loop == [False]


def test_grid_logs_one_info_summary_per_generation(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """一覧の生成ごとに釣り場数・失敗数・所要時間を INFO で 1 回記録する。"""
    failing = _add_spot(comparison_app, "A堤防")
    _add_spot(comparison_app, "B港")
    fake_conditions.set_result(failing, RuntimeError("boom"))
    caplog.set_level(logging.INFO, logger="app.comparison")

    comparison_client.get(GRID_URL)

    summaries = [
        record
        for record in caplog.records
        if record.name == "app.comparison"
        and record.levelno == logging.INFO
        and record.getMessage().startswith("comparison grid generated")
    ]
    assert len(summaries) == 1
    message = summaries[0].getMessage()
    assert "spots=2" in message
    assert "failed=1" in message
    assert "elapsed_ms=" in message


def test_grid_route_has_no_sort_parameter() -> None:
    """潮位で並べ替える引数を持たない（4.5）。宣言したクエリ引数はない。"""
    route = next(r for r in router.routes if isinstance(r, APIRoute) and r.path == GRID_URL)
    assert route.methods == {"GET"}
    assert route.dependant.query_params == []


def test_grid_ignores_sort_requests(comparison_app: FastAPI, comparison_client: TestClient) -> None:
    _add_spot(comparison_app, "B港")
    _add_spot(comparison_app, "A堤防")
    html = comparison_client.get(f"{GRID_URL}?sort=tide&order=desc").text
    assert _row_names(html) == ["A堤防", "B港"]


# --- 行とセル（4.3） ---------------------------------------------------------------
# 既定の一覧は翌日（2026-12-10、潮回りは中潮）、3 時間ごと・日中（4,7,10,13,16,19 時）。

DETAIL_TARGET = "#comparison-detail"


def _row(html: str, spot: SpotDTO) -> str:
    match = re.search(
        rf'<tr class="comparison-row[^"]*" data-spot-id="{spot.id}">.*?</tr>', html, re.S
    )
    assert match is not None
    return match.group(0)


def _row_header(row: str) -> str:
    match = re.search(r'<th scope="row".*?</th>', row, re.S)
    assert match is not None
    return match.group(0)


def _cells(row: str) -> list[str]:
    return re.findall(r'<td class="comparison-cell[^"]*".*?</td>', row, re.S)


def _cell_hour(cell: str) -> str:
    match = re.search(r'data-hour="(\d+)"', cell)
    assert match is not None
    return match.group(1)


def _text(fragment: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def _grid_for(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
    **conditions_kwargs: Any,
) -> tuple[SpotDTO, str]:
    spot = _add_spot(comparison_app, "A堤防")
    fake_conditions.set_result(spot, make_conditions(**conditions_kwargs))
    response = comparison_client.get(GRID_URL)
    assert response.status_code == 200
    return spot, response.text


def test_row_header_shows_day_summary_and_jma_tide(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """名前・種別・日の出入り・潮回り・満干の時刻・潮位のソースと基準面（1.2, 3.5, 4.1, 4.2）。"""
    spot, html = _grid_for(comparison_app, comparison_client, fake_conditions, make_conditions)
    row = _row(html, spot)
    header = _text(_row_header(row))

    assert "A堤防" in header
    assert "堤防" in header
    assert "日の出 06:45" in header
    assert "日の入り 16:30" in header
    assert "中潮" in header
    assert "満潮 06:20 18:20" in header
    assert "干潮 00:20 12:20" in header
    assert "気象庁潮位表" in header
    assert "潮位表基準面" in header
    assert "東京（TK、自動選択 8.4 km）" in header
    assert "推定" not in header
    assert "代替" not in header
    assert "data-notice" not in row
    # 潮位の値（cm）は一覧に出さない（詳細で基準面と併記する）
    assert "cm" not in row


def test_row_header_shows_fallback_tide_with_reason_and_estimated_marks(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """代替潮位は代替値であること・理由・基準面と、満干の推定印を示す（4.1, 4.3）。"""
    spot, html = _grid_for(
        comparison_app, comparison_client, fake_conditions, make_conditions, tide="fallback"
    )
    row = _row(html, spot)
    header = _text(_row_header(row))

    assert "代替値（Open-Meteo 海面高度）" in header
    assert "平均海面" in header
    assert "代替の理由: 近くに潮位表の観測地点がありません" in header
    assert "満潮 06:00 推定 18:00 推定" in header
    assert "干潮 00:00 推定 12:00 推定" in header
    assert 'data-notice="tide_fallback"' in row
    assert "潮位は代替値（平均海面基準）: 近くに潮位表の観測地点がありません" in header


def test_row_without_tide_data_shows_no_data(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """潮汐データがなければ潮位・満干を「データなし」と表示する（4.6）。"""
    spot, html = _grid_for(
        comparison_app, comparison_client, fake_conditions, make_conditions, tide="none"
    )
    row = _row(html, spot)
    header = _text(_row_header(row))

    assert "潮位・満干 データなし" in header
    assert "満潮" not in header
    assert "気象庁潮位表" not in header
    cells = _cells(row)
    assert cells
    for cell in cells:
        assert "潮 データなし" in _text(cell)


def test_row_shows_quality_notices_in_order(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """遠方格子点・欠損ソース・古いデータの警告を行に出す（8.1, 8.3, 8.4）。"""
    far = _add_spot(comparison_app, "A堤防")
    missing = _add_spot(comparison_app, "B港")
    fake_conditions.set_result(far, make_conditions(far_grid_km=8.3, stale=[SourceKind.FORECAST]))
    fake_conditions.set_result(missing, make_conditions(missing=[SourceKind.MARINE]))

    html = comparison_client.get(GRID_URL).text

    far_row = _row(html, far)
    assert re.findall(r'data-notice="(\w+)"', far_row) == ["far_grid", "stale"]
    far_text = _text(far_row)
    assert "波の値は約 8.3 km 沖合の予報地点のもの（沖合の状況）" in far_text
    assert "古いデータを表示中（気象: 12/9 02:00 取得）" in far_text

    missing_row = _row(html, missing)
    assert re.findall(r'data-notice="(\w+)"', missing_row) == ["missing_source"]
    assert "取得できなかったデータ: 波" in _text(missing_row)


def test_cells_show_score_conditions_and_open_the_detail_panel(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """セルにスコアの数値と帯・主な加点・条件値を描き、詳細パネルを開くボタンにする
    （3.1, 3.2, 3.3, 6.2, 6.5）。潮位のグラフは描かない（4.4）。"""
    spot, html = _grid_for(comparison_app, comparison_client, fake_conditions, make_conditions)
    cells = _cells(_row(html, spot))

    assert [_cell_hour(c) for c in cells] == ["4", "7", "10", "13", "16", "19"]
    for cell in cells:
        text = _text(cell)
        score = re.search(
            r'<span class="comparison-score score-(good|fair|poor)">(\d+)</span>', cell
        )
        assert score is not None  # 数値と帯の色クラス（6.5）
        assert 0 <= int(score.group(2)) <= 100
        assert "風 3.0 m/s" in text
        assert "最大 5.0 m/s" in text
        assert "北" in text
        assert "追い風" in text
        assert "天気 晴れ" in text
        assert "降水 0.0 mm" in text
        assert "波 0.6 m" in text
        assert re.search(r"潮 (上げ|下げ|満潮付近|干潮付近)", text)
        assert "一部欠損" not in text
        assert "算出不可" not in text
        assert re.search(r"\S+ \+\d+", text)  # 主な加点（6.2）
        button = re.search(r"<button [^>]*>", cell)
        assert button is not None
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', button.group(0)))
        assert attrs["type"] == "button"
        assert attrs["hx-target"] == DETAIL_TARGET
        assert attrs["hx-get"] == (
            f"/compare/detail?spot_id={spot.id}&amp;date=2026-12-10&amp;hour={_cell_hour(cell)}"
        )
    assert "<svg" not in html
    assert "<canvas" not in html


def test_cells_show_top_minus_item(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """減点が最も大きい項目の名前と点数を表示する（6.2）。"""
    spot, html = _grid_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        hourly={"wave_height_m": 3.0},
    )
    for cell in _cells(_row(html, spot)):
        assert re.search(r"波高 −\d+", _text(cell))


def test_best_score_in_row_is_highlighted_once(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """行内の最高スコアのセルだけを強調し、色だけでなく文字でも示す（6.6）。"""
    best_at = datetime(2026, 12, 10, 13, tzinfo=JST)
    spot, html = _grid_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        hourly={"wind_speed_ms": 9.0, "wave_height_m": 2.0},
        hourly_overrides={best_at: {"wind_speed_ms": 1.0, "wave_height_m": 0.3}},
    )
    cells = _cells(_row(html, spot))
    best = [c for c in cells if "is-best" in c]
    assert len(best) == 1
    assert _cell_hour(best[0]) == "13"
    assert "最高" in _text(best[0])
    assert sum("最高" in _text(c) for c in cells) == 1


def test_cells_show_partial_missing_mark_and_dash_for_missing_values(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """欠けた値は「—」で表示し 0 にしない。一部の採点項目がデータなしなら印を付ける（3.7, 7.2）。"""
    spot, html = _grid_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        missing=[SourceKind.MARINE],
    )
    cells = _cells(_row(html, spot))
    assert cells
    for cell in cells:
        text = _text(cell)
        assert "波 —" in text
        assert "波 0" not in text
        assert "一部欠損" in text
        assert re.search(r'class="comparison-score score-\w+">\d+<', cell)


def test_cells_show_not_computable_when_wind_wave_and_rain_are_missing(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """風速・波高・降水がすべて欠けたら「算出不可」と表示し、強調しない（7.3, 6.6）。"""
    spot, html = _grid_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        missing=[SourceKind.FORECAST, SourceKind.MARINE],
    )
    cells = _cells(_row(html, spot))
    assert cells
    for cell in cells:
        text = _text(cell)
        assert "算出不可" in text
        assert "score-none" in cell
        assert "風 —" in text
        assert "最大 —" in text
        assert "降水 —" in text
        assert "波 —" in text
        assert "天気 —" in text
        assert "is-best" not in cell


def test_failed_row_shows_only_the_failure_message(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """取得に失敗した行は失敗メッセージだけを描き、他の行は通常どおり（7.4）。"""
    failing = _add_spot(comparison_app, "A堤防")
    ok = _add_spot(comparison_app, "B港")
    fake_conditions.set_result(failing, RuntimeError("boom"))
    fake_conditions.set_result(ok, make_conditions(far_grid_km=8.3))

    html = comparison_client.get(GRID_URL).text

    failed_row = _row(html, failing)
    assert FETCH_FAILED_MESSAGE in failed_row
    assert _cells(failed_row) == []
    assert "data-notice" not in failed_row
    assert "日の出" not in failed_row
    assert "<button" not in failed_row

    ok_row = _row(html, ok)
    assert len(_cells(ok_row)) == 6
    assert "日の出 06:45" in _text(ok_row)
    assert 'data-notice="far_grid"' in ok_row


def test_spot_name_is_escaped_in_rows(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """釣り場名は自動エスケープされる（Security Considerations）。"""
    _add_spot(comparison_app, "<b>堤防</b>")
    html = comparison_client.get(GRID_URL).text
    assert "&lt;b&gt;堤防&lt;/b&gt;" in html
    assert "<b>堤防</b>" not in html


def test_stylesheet_defines_list_band_notice_and_detail_styles(
    comparison_client: TestClient,
) -> None:
    """一覧・スコア帯・警告・詳細パネルのスタイルを用意する（6.5）。"""
    css = comparison_client.get("/static/comparison/comparison.css").text
    for selector in (
        ".comparison-table",
        ".comparison-cell-button",
        ".score-good",
        ".score-fair",
        ".score-poor",
        ".score-none",
        ".is-best",
        ".comparison-notices",
        ".comparison-row-failure",
        ".comparison-detail",
    ):
        assert selector in css


# --- セル詳細（4.4） ---------------------------------------------------------------
# 既定の条件データ: 2026-12-10（木）の 6 時は朝まずめ・満潮付近、潮回りは中潮。

DETAIL_NOT_FOUND_MESSAGE = "釣り場が見つかりません"
DETAIL_INVALID_MESSAGE = "指定された日時は表示できません"
DETAIL_REFERENCE_NOTE = "スコアは条件から機械的に算出した参考値です"
NOT_COMPUTABLE_REASON = "風速・波高・降水のデータがすべてないため、スコアを算出できません"
ITEM_LABELS = ["風速", "風向き", "波高", "降水", "潮の動き", "潮回り", "まずめ"]


def _detail_url(spot_id: object, day: str = "2026-12-10", hour: object = 6) -> str:
    return f"{DETAIL_PATH}?spot_id={spot_id}&date={day}&hour={hour}"


def _signed(points: int) -> str:
    if points > 0:
        return f"+{points}"
    if points < 0:
        return f"−{-points}"
    return "0"


def _item_rows(html: str) -> list[str]:
    return re.findall(r'<tr class="comparison-detail-item[^"]*".*?</tr>', html, re.S)


def _item_cells(row: str) -> list[str]:
    return [_text(cell) for cell in re.findall(r"<t[dh][^>]*>.*?</t[dh]>", row, re.S)]


def _condition_lines(html: str) -> dict[str, str]:
    match = re.search(r'<dl class="comparison-detail-conditions">.*?</dl>', html, re.S)
    assert match is not None
    return {
        _text(label): _text(value)
        for label, value in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", match.group(0), re.S)
    }


def _expected_detail(
    spot: SpotDTO, conditions: Any, config: ComparisonConfig, day: date, hour: int
) -> DetailView:
    return build_detail(spot, conditions, datetime.combine(day, time(hour), tzinfo=JST), config)


def _detail_for(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
    **conditions_kwargs: Any,
) -> tuple[SpotDTO, Any, Any]:
    spot = _add_spot(comparison_app, "A堤防")
    conditions = make_conditions(**conditions_kwargs)
    fake_conditions.set_result(spot, conditions)
    response = comparison_client.get(_detail_url(spot.id))
    return spot, conditions, response


def test_detail_route_is_registered_on_the_detail_path() -> None:
    paths = {route.path for route in router.routes if isinstance(route, APIRoute)}
    assert DETAIL_PATH == "/compare/detail"
    assert DETAIL_PATH in paths


def test_detail_shows_breakdown_formula_and_conditions(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
    comparison_config: ComparisonConfig,
) -> None:
    """採点内訳 7 行と「基準点 ＋ 合計 ＝ raw_total」、全条件値（3.6, 6.3, 6.4）。"""
    spot, conditions, response = _detail_for(
        comparison_app, comparison_client, fake_conditions, make_conditions
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "<html" not in html  # 詳細パネル用の部分 HTML
    expected = _expected_detail(spot, conditions, comparison_config, date(2026, 12, 10), 6)
    score = expected.score
    assert score.score is not None and score.raw_total is not None
    assert not score.clamped

    text = _text(html)
    assert "A堤防" in text
    assert "堤防" in text
    assert "12/10（木）06:00" in text
    assert DETAIL_REFERENCE_NOTE in text  # 参考値の注記（6.1）
    assert f'class="comparison-score score-{expected.band}">{score.score}<' in html

    rows = _item_rows(html)
    assert len(rows) == 7
    assert [_item_cells(row)[0] for row in rows] == ITEM_LABELS
    for row, item in zip(rows, score.items, strict=True):
        assert f'data-item="{item.key.value}"' in row
        assert _item_cells(row) == [
            item.label_ja,
            item.value_text if item.value_text is not None else "—",
            _signed(item.points),
            item.explanation,
        ]
    total = sum(item.points for item in score.items)
    assert score.base_points + total == score.raw_total
    formula = f"基準点 {score.base_points} ＋ 項目の点の合計 {_signed(total)} ＝ {score.raw_total}"
    assert formula in text
    assert "範囲に収め" not in text
    assert "算出できません" not in text

    lines = _condition_lines(html)
    assert lines == {line.label: line.value_text for line in expected.conditions}
    assert len(lines) == 17
    assert lines["うねりの波高"] == "0.4 m"
    assert lines["うねりの周期"] == "9.0 秒"
    assert lines["波の周期"] == "6.0 秒"
    # 潮位の値には基準面を併記する（4.1）
    assert re.fullmatch(r"-?\d+ cm（潮位表基準面）", lines["潮位"])
    assert expected.fetched_at_label is not None
    assert expected.fetched_at_label in text


def test_detail_requests_conditions_once_with_the_same_window(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """詳細は対象の 1 釣り場について一覧と同じ窓（今日〜3 日後）で 1 回だけ要求する（11.3）。"""
    spot = _add_spot(comparison_app, "A堤防", tide_station_override="QS")
    for day in ("2026-12-09", "2026-12-12"):
        assert comparison_client.get(_detail_url(spot.id, day)).status_code == 200
    calls = fake_conditions.calls_for(spot)
    assert len(calls) == 2
    for call in calls:
        assert call.start_date.isoformat() == "2026-12-09"
        assert call.end_date.isoformat() == "2026-12-12"
        assert call.tide_station_code == "QS"


def test_detail_shows_fallback_tide_with_mean_sea_level_datum(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """代替潮位の値には平均海面の基準面を併記し、代替の警告を出す（4.1, 4.3）。"""
    _, _, response = _detail_for(
        comparison_app, comparison_client, fake_conditions, make_conditions, tide="fallback"
    )
    assert response.status_code == 200
    html = response.text
    assert re.fullmatch(r"-?\d+ cm（平均海面）", _condition_lines(html)["潮位"])
    assert 'data-notice="tide_fallback"' in html


def test_detail_without_tide_data_shows_no_data(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """潮汐データがなければ潮位・潮の動きは「データなし」（4.6）。"""
    _, _, response = _detail_for(
        comparison_app, comparison_client, fake_conditions, make_conditions, tide="none"
    )
    lines = _condition_lines(response.text)
    assert lines["潮位"] == "データなし"
    assert lines["潮の動き"] == "データなし"


def test_detail_shows_dash_for_missing_values_and_missing_items(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """欠けた値は「—」、採点項目は 0 点「データなし」（3.7, 7.1）。"""
    _, _, response = _detail_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        missing=[SourceKind.MARINE],
    )
    html = response.text
    lines = _condition_lines(html)
    for label in ("有義波高", "波の周期", "波向", "うねりの波高", "うねりの周期", "うねりの波向"):
        assert lines[label] == "—"
    wave_row = next(row for row in _item_rows(html) if 'data-item="wave"' in row)
    assert _item_cells(wave_row) == ["波高", "—", "0", "データなし"]
    assert 'data-notice="missing_source"' in html


def test_detail_notes_when_the_total_is_clamped(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
    comparison_config: ComparisonConfig,
) -> None:
    """合計が 0〜100 の外なら範囲に収めたことを示す（6.4）。"""
    config = comparison_config.model_copy(
        update={"scoring": comparison_config.scoring.model_copy(update={"base_points": 100})}
    )
    comparison_app.dependency_overrides[get_comparison_config] = lambda: config
    spot, conditions, response = _detail_for(
        comparison_app, comparison_client, fake_conditions, make_conditions
    )
    expected = _expected_detail(spot, conditions, config, date(2026, 12, 10), 6)
    assert expected.score.clamped
    assert expected.score.raw_total is not None and expected.score.raw_total > 100

    text = _text(response.text)
    total = sum(item.points for item in expected.score.items)
    assert f"基準点 100 ＋ 項目の点の合計 {_signed(total)} ＝ {expected.score.raw_total}" in text
    assert "0〜100 の範囲に収めたため、スコアは 100 です" in text


def test_detail_shows_reason_when_score_is_not_computable(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    make_conditions: Callable[..., Any],
) -> None:
    """風速・波高・降水がすべて欠けたら算出不可とその理由を示し、合計式は出さない（7.3）。"""
    _, _, response = _detail_for(
        comparison_app,
        comparison_client,
        fake_conditions,
        make_conditions,
        missing=[SourceKind.FORECAST, SourceKind.MARINE],
    )
    assert response.status_code == 200
    html = response.text
    text = _text(html)
    assert "算出不可" in text
    assert "score-none" in html
    assert NOT_COMPUTABLE_REASON in text
    assert "基準点" not in text
    assert len(_item_rows(html)) == 7


def test_detail_allows_spots_that_are_not_comparison_targets(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """比較対象フラグが外れた釣り場でも詳細は読める（API Contract）。"""
    spot = _add_spot(comparison_app, "C浜", is_comparison_target=False)
    response = comparison_client.get(_detail_url(spot.id))
    assert response.status_code == 200
    assert "C浜" in response.text


@pytest.mark.parametrize("spot_id", ["999", "abc", "-1", ""])
def test_detail_returns_404_partial_for_unknown_spot(
    comparison_client: TestClient, fake_conditions: Any, spot_id: str
) -> None:
    response = comparison_client.get(_detail_url(spot_id))
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert DETAIL_NOT_FOUND_MESSAGE in response.text
    assert "<html" not in response.text
    assert fake_conditions.call_count == 0


@pytest.mark.parametrize(
    ("day", "hour"),
    [
        ("2026-12-10", "24"),
        ("2026-12-10", "-1"),
        ("2026-12-10", "abc"),
        ("2026-12-10", ""),
        ("2026-12-10", "６"),  # 全角の 6
        ("2026-12-08", "6"),  # 昨日
        ("2026-12-13", "6"),  # 4 日後
        ("2026-13-01", "6"),
        ("", "6"),
    ],
)
def test_detail_returns_422_partial_for_invalid_date_or_hour(
    comparison_app: FastAPI,
    comparison_client: TestClient,
    fake_conditions: Any,
    day: str,
    hour: str,
) -> None:
    spot = _add_spot(comparison_app, "A堤防")
    response = comparison_client.get(_detail_url(spot.id, day, hour))
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("text/html")
    assert DETAIL_INVALID_MESSAGE in response.text
    assert "<html" not in response.text
    assert fake_conditions.call_count == 0


def test_detail_returns_422_partial_when_date_and_hour_are_absent(
    comparison_client: TestClient,
) -> None:
    response = comparison_client.get(f"{DETAIL_PATH}?spot_id=1")
    assert response.status_code == 422
    assert DETAIL_INVALID_MESSAGE in response.text


@pytest.mark.parametrize("hour", ["0", "23"])
def test_detail_accepts_hour_bounds(
    comparison_app: FastAPI, comparison_client: TestClient, hour: str
) -> None:
    spot = _add_spot(comparison_app, "A堤防")
    response = comparison_client.get(_detail_url(spot.id, "2026-12-12", hour))
    assert response.status_code == 200
    assert f"12/12（土）{int(hour):02d}:00" in _text(response.text)


def test_detail_shows_failure_message_when_conditions_fail(
    comparison_app: FastAPI, comparison_client: TestClient, fake_conditions: Any
) -> None:
    """条件データの取得に失敗したら失敗メッセージを詳細パネルに出す（7.4）。"""
    spot = _add_spot(comparison_app, "A堤防")
    fake_conditions.set_result(spot, RuntimeError("boom"))
    response = comparison_client.get(_detail_url(spot.id))
    assert response.status_code == 200
    assert FETCH_FAILED_MESSAGE in response.text
    assert _item_rows(response.text) == []


def test_detail_returns_500_partial_when_reading_the_spot_fails(
    comparison_client: TestClient, fake_conditions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise OperationalError("SELECT spots", {}, Exception("database is locked"))

    monkeypatch.setattr(spot_service, "get_spot", broken)
    response = comparison_client.get(_detail_url(1))
    assert response.status_code == 500
    assert "詳細を読み込めませんでした" in response.text
    assert "<html" not in response.text
    assert fake_conditions.call_count == 0


def test_detail_reads_the_spot_in_a_worker_thread(
    comparison_app: FastAPI, comparison_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同期の釣り場の読み取りはイベントループ上で実行しない（スレッドに逃がす）。"""
    spot = _add_spot(comparison_app, "A堤防")
    original = spot_service.get_spot
    on_event_loop: list[bool] = []

    def spy(session: Any, spot_id: int) -> SpotDTO | None:
        try:
            asyncio.get_running_loop()
            on_event_loop.append(True)
        except RuntimeError:
            on_event_loop.append(False)
        return original(session, spot_id)

    monkeypatch.setattr(spot_service, "get_spot", spy)
    assert comparison_client.get(_detail_url(spot.id)).status_code == 200
    assert on_event_loop == [False]


def test_detail_escapes_the_spot_name(
    comparison_app: FastAPI, comparison_client: TestClient
) -> None:
    """釣り場名は自動エスケープされる（Security Considerations）。"""
    spot = _add_spot(comparison_app, "<b>堤防</b>")
    html = comparison_client.get(_detail_url(spot.id)).text
    assert "&lt;b&gt;堤防&lt;/b&gt;" in html
    assert "<b>堤防</b>" not in html
