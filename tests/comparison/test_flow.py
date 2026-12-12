"""比較の主要な流れの通しの HTTP テスト（6.2、FlowTests）。

要件 1.6, 2.1, 2.7, 2.8, 3.6, 11.1, 11.3。

既定の機能一覧（``app.main.DEFAULT_FEATURES``）で組み立てた実アプリを TestClient で起動し、
ブラウザ（htmx）がたどる順に要求する: 釣り場の登録と比較対象の指定 → 比較画面の枠 →
枠の ``hx-get`` で一覧 → 一覧に同梱された切り替え UI（帯域外更新）の ``hx-get`` で
日付の切り替え → 一覧のセルの ``hx-get`` でセル詳細。各応答から次の要求の URL を取り出し、
内容がつながることを確かめる。

- 釣り場: 実際の釣り場サービス（一時ファイルの SQLite）。登録と比較対象の指定は
  釣り場画面の HTTP で行う
- 条件データ: ``get_conditions_service`` をフェイク（``fake_conditions``）に差し替える
- 時計: 比較側の ``get_clock`` とフェイクは同じ固定時計（2026-12-09 09:00 JST、今日 = 12/9（水））
- 設定: 差し替えず同梱の既定設定（環境変数を外し、キャッシュを前後で消す）
- 外部 HTTP は conftest の ``block_network`` で遮断済み
"""

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.comparison.feature import COMPARISON_FEATURE
from app.comparison.router import get_clock
from app.conditions.dependencies import get_conditions_service
from app.core.app_factory import create_app
from app.core.config import Settings
from app.spots import service as spot_service
from app.spots.models import SpotDTO

# 固定時計の今日（2026-12-09）から 3 日後までが、条件データを要求する期間（2.1, 11.3）
WINDOW = ("2026-12-09", "2026-12-12")
# 比較画面の既定の表示: 翌日・3 時間ごと・日中
DEFAULT_GRID_URL = "/compare/grid?date=2026-12-10&step=3&range=day"

# 比較機能の経路（すべて GET、1.6）
COMPARE_PATHS = {"/compare", "/compare/grid", "/compare/detail"}

TARGET_NAMES = ("A堤防", "B港")
OTHER_NAME = "C浜"


# --- アプリの起動 -----------------------------------------------------------------------


@pytest.fixture
def flow_app(
    test_settings: Settings,
    fixed_clock: Any,
    fake_conditions: Any,
    clear_comparison_config_cache: None,
) -> Iterator[FastAPI]:
    """既定の機能一覧のアプリ。比較側の時計と条件データサービスだけを差し替える。"""
    from app.main import DEFAULT_FEATURES

    app = create_app(test_settings, DEFAULT_FEATURES)
    app.dependency_overrides[get_clock] = lambda: fixed_clock
    app.dependency_overrides[get_conditions_service] = lambda: fake_conditions
    try:
        yield app
    finally:
        app.state.engine.dispose()


@pytest.fixture
def flow_client(flow_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(flow_app) as client:
        yield client


# --- 釣り場の準備（釣り場画面の HTTP） ----------------------------------------------------


def _register(client: TestClient, name: str, lat: str, lon: str, spot_type: str) -> None:
    form = {
        "name": name,
        "lat": lat,
        "lon": lon,
        "spot_type": spot_type,
        "sea_bearing_deg": "180",
        "memo": f"{name}のメモ",
        "is_comparison_target": "",
        "tide_station_override": "",
    }
    response = client.post("/spots", data=form, follow_redirects=False)
    assert response.status_code == 303


def _all_spots(app: FastAPI) -> list[SpotDTO]:
    session = app.state.session_factory()
    try:
        return spot_service.list_spots(session)
    finally:
        session.close()


def _get_spot(app: FastAPI, spot_id: int) -> SpotDTO | None:
    session = app.state.session_factory()
    try:
        return spot_service.get_spot(session, spot_id)
    finally:
        session.close()


def _spot_by_name(app: FastAPI, name: str) -> SpotDTO:
    [spot] = [spot for spot in _all_spots(app) if spot.name == name]
    return spot


def _prepare_spots(app: FastAPI, client: TestClient) -> list[SpotDTO]:
    """3 件を登録し、A堤防・B港だけを比較対象にする。比較対象の DTO を名前順で返す。"""
    _register(client, "B港", "35.20", "139.60", "breakwater")
    _register(client, OTHER_NAME, "35.30", "139.70", "surf")
    _register(client, "A堤防", "35.10", "139.50", "rocky")
    for name in TARGET_NAMES:
        spot_id = _spot_by_name(app, name).id
        response = client.post(f"/spots/{spot_id}/comparison-target", data={"value": "true"})
        assert response.status_code == 200
    return [_spot_by_name(app, name) for name in TARGET_NAMES]


def _spots_snapshot(app: FastAPI, client: TestClient) -> tuple[list[SpotDTO], list[Any], str]:
    """釣り場データの状態: 一覧（公開の読み取り）、ID ごとの読み取り、釣り場一覧画面の HTML。"""
    spots = _all_spots(app)
    by_id = [_get_spot(app, spot.id) for spot in spots]
    page = client.get("/spots")
    assert page.status_code == 200
    return spots, by_id, page.text


# --- HTML から次の要求の URL を取り出す ---------------------------------------------------


@dataclass(frozen=True)
class Link:
    """切り替え UI の 1 リンク。"""

    href: str
    grid_url: str  # hx-get
    push_url: str  # hx-push-url
    target: str  # hx-target
    selected: bool
    text: str  # 表示文（タグを除き、空白を 1 つにそろえる）


def _attr(tag: str, name: str) -> str:
    match = re.search(rf'\s{name}="([^"]*)"', tag)
    assert match is not None, f"{name} がありません: {tag}"
    return html.unescape(match.group(1))


def _controls(page: str, *, oob: bool) -> dict[str, list[Link]]:
    """``#comparison-controls`` の切り替えリンクを、グループ名（日付・表示間隔・表示範囲）ごとに
    返す。"""
    match = re.search(r'(<nav id="comparison-controls"[^>]*>)(.*?)</nav>', page, re.S)
    assert match is not None, "切り替え UI がありません"
    assert ('hx-swap-oob="true"' in match.group(1)) is oob
    groups: dict[str, list[Link]] = {}
    for title, body in re.findall(
        r'<span class="control-title">([^<]*)</span>(.*?)</ul>', match.group(2), re.S
    ):
        links = []
        for tag, inner in re.findall(r"(<a\b[^>]*>)(.*?)</a>", body, re.S):
            links.append(
                Link(
                    href=_attr(tag, "href"),
                    grid_url=_attr(tag, "hx-get"),
                    push_url=_attr(tag, "hx-push-url"),
                    target=_attr(tag, "hx-target"),
                    selected='class="is-selected"' in tag,
                    text=" ".join(re.sub(r"<[^>]+>", " ", inner).split()),
                )
            )
        groups[title] = links
    return groups


def _all_links(groups: dict[str, list[Link]]) -> list[Link]:
    return [link for links in groups.values() for link in links]


def _selected(links: list[Link]) -> Link:
    [link] = [link for link in links if link.selected]
    return link


def _frame_grid_url(page: str) -> str:
    match = re.search(r'<div id="comparison-grid"[^>]*?\shx-get="([^"]*)"', page, re.S)
    assert match is not None, "一覧領域の hx-get がありません"
    return html.unescape(match.group(1))


@dataclass(frozen=True)
class Cell:
    spot_id: int
    hour: int
    detail_url: str
    score: str


def _rows(grid: str) -> dict[str, list[Cell]]:
    """一覧の行（釣り場名 → セル）。セルは詳細の URL（hx-get）と表示中のスコアを持つ。"""
    rows: dict[str, list[Cell]] = {}
    for spot_id, body in re.findall(
        r'<tr class="comparison-row[^"]*" data-spot-id="(\d+)">(.*?)</tr>', grid, re.S
    ):
        name = re.search(r'<span class="comparison-spot-name">([^<]*)</span>', body)
        assert name is not None
        cells = []
        for hour, button_tag, button_body in re.findall(
            r'<td class="comparison-cell" data-hour="(\d+)">\s*(<button\b[^>]*>)(.*?)</button>',
            body,
            re.S,
        ):
            score = re.search(
                r'<span class="comparison-score score-\w+">([^<]*)</span>', button_body
            )
            assert score is not None
            cells.append(
                Cell(
                    spot_id=int(spot_id),
                    hour=int(hour),
                    detail_url=_attr(button_tag, "hx-get"),
                    score=score.group(1),
                )
            )
        rows[name.group(1)] = cells
    return rows


def _caption(grid: str) -> str:
    match = re.search(r"<caption>([^<]*)</caption>", grid)
    assert match is not None
    return match.group(1)


# --- 条件データの要求の検査 ---------------------------------------------------------------


def _assert_one_request_per_spot(
    fake_conditions: Any, spots: list[SpotDTO], calls_before: int
) -> None:
    """直前の 1 回の描画で、釣り場ごとに 1 回だけ、今日〜3 日後の期間で要求したこと。

    要件 2.1, 11.3。
    """
    new_calls = fake_conditions.calls[calls_before:]
    assert len(new_calls) == len(spots)
    assert sorted((c.lat, c.lon) for c in new_calls) == sorted((s.lat, s.lon) for s in spots)
    assert {(c.start_date.isoformat(), c.end_date.isoformat()) for c in new_calls} == {WINDOW}


# --- 通しの流れ ---------------------------------------------------------------------------


def test_frame_grid_date_switch_and_detail_connect(
    flow_app: FastAPI, flow_client: TestClient, fake_conditions: Any
) -> None:
    """枠 → 一覧 → 日付の切り替え → セル詳細を、各応答の URL をたどって要求し、内容がつながる。

    要件 2.1, 2.7, 2.8, 3.6, 11.1, 11.3。あわせて、一連の操作の前後で釣り場データが
    変わらない（1.6）。
    """
    client = flow_client
    targets = _prepare_spots(flow_app, client)
    before = _spots_snapshot(flow_app, client)

    # 1) 比較画面の枠: 条件データを要求せず、切り替え UI と一覧の遅延読み込みの URL を返す（11.1）
    frame = client.get("/compare")
    assert frame.status_code == 200
    assert fake_conditions.call_count == 0
    grid_url = _frame_grid_url(frame.text)
    assert grid_url == DEFAULT_GRID_URL
    frame_controls = _controls(frame.text, oob=False)
    assert list(frame_controls) == ["日付", "表示間隔", "表示範囲"]
    # 日付は今日〜3 日後の 4 日で、既定は翌日（2.1）
    date_links = frame_controls["日付"]
    assert [link.text for link in date_links] == [
        "今日 12/9（水）",
        "明日 12/10（木）",
        "2日後 12/11（金）",
        "3日後 12/12（土）",
    ]
    assert _selected(date_links).grid_url == grid_url

    # 2) 枠の hx-get で一覧: 比較対象だけが名前順に並び、切り替え UI を帯域外更新で同梱する（2.7）
    calls = fake_conditions.call_count
    grid = client.get(grid_url)
    assert grid.status_code == 200
    _assert_one_request_per_spot(fake_conditions, targets, calls)
    rows = _rows(grid.text)
    assert list(rows) == list(TARGET_NAMES)
    assert OTHER_NAME not in grid.text
    assert _caption(grid.text).startswith("12/10（木）")
    assert {cell.hour for cell in rows["A堤防"]} == {4, 7, 10, 13, 16, 19}
    grid_controls = _controls(grid.text, oob=True)
    assert _all_links(grid_controls) == _all_links(frame_controls)

    # 3) 同梱の切り替え UI の日付タブ（3 日後）をたどる: 一覧だけを取得し、URL を更新する（2.7）
    [day3] = [link for link in grid_controls["日付"] if "3日後" in link.text]
    assert day3.grid_url == "/compare/grid?date=2026-12-12&step=3&range=day"
    assert day3.target == "#comparison-grid"
    assert day3.push_url == day3.href == "/compare?date=2026-12-12&step=3&range=day"
    calls = fake_conditions.call_count
    switched = client.get(day3.grid_url)
    assert switched.status_code == 200
    _assert_one_request_per_spot(fake_conditions, targets, calls)
    assert _caption(switched.text).startswith("12/12（土）")
    switched_controls = _controls(switched.text, oob=True)
    assert _selected(switched_controls["日付"]).grid_url == day3.grid_url
    assert _selected(switched_controls["表示間隔"]).text == "3 時間ごと"
    assert _selected(switched_controls["表示範囲"]).text == "日中"
    switched_rows = _rows(switched.text)
    assert list(switched_rows) == list(TARGET_NAMES)
    for cells in switched_rows.values():
        assert all("date=2026-12-12&" in cell.detail_url for cell in cells)

    # 3') 更新後の URL（hx-push-url）を開くと、同じ選択内容で一覧を読む枠になる（2.8）
    calls = fake_conditions.call_count
    reopened = client.get(day3.push_url)
    assert reopened.status_code == 200
    assert fake_conditions.call_count == calls
    assert _frame_grid_url(reopened.text) == day3.grid_url

    # 4) 一覧のセル（B港・13 時）の hx-get でセル詳細: 同じ釣り場・日付・時刻・スコア（3.6）
    spot_b = targets[1]
    [cell] = [cell for cell in switched_rows["B港"] if cell.hour == 13]
    assert cell.spot_id == spot_b.id
    assert cell.detail_url == f"/compare/detail?spot_id={spot_b.id}&date=2026-12-12&hour=13"
    calls = fake_conditions.call_count
    detail = client.get(cell.detail_url)
    assert detail.status_code == 200
    _assert_one_request_per_spot(fake_conditions, [spot_b], calls)
    assert '<span class="comparison-detail-spot">B港</span>' in detail.text
    assert '<span class="comparison-detail-time">12/12（土）13:00</span>' in detail.text
    detail_score = re.search(
        r'<p class="comparison-detail-score">.*?<span class="comparison-score score-\w+">'
        r"([^<]*)</span>",
        detail.text,
        re.S,
    )
    assert detail_score is not None
    assert detail_score.group(1) == cell.score
    # 詳細には一覧にない条件値（うねり・潮位の値と基準面）も出る
    assert "うねり" in detail.text
    assert "潮位表基準面" in detail.text

    # 比較画面の一連の操作の前後で、釣り場データは変わらない（1.6）
    assert _spots_snapshot(flow_app, client) == before


def test_every_switch_requests_each_spot_once_within_fixed_window(
    flow_app: FastAPI, flow_client: TestClient, fake_conditions: Any
) -> None:
    """日付・表示間隔・表示範囲のどの切り替えでも、1 回の一覧表示につき釣り場ごとに 1 回だけ、
    今日〜3 日後の同じ期間で条件データを要求する（2.1, 11.3）。釣り場データは変わらない（1.6）。
    """
    client = flow_client
    targets = _prepare_spots(flow_app, client)
    before = _spots_snapshot(flow_app, client)

    grid = client.get(_frame_grid_url(client.get("/compare").text))
    assert grid.status_code == 200
    # 表示間隔と表示範囲を先に「1 時間ごと」「終日」に切り替え、その状態で日付を順にたどる
    controls = _controls(grid.text, oob=True)
    visited: list[str] = []
    for group, label in (("表示間隔", "1 時間ごと"), ("表示範囲", "終日")):
        [link] = [link for link in controls[group] if link.text == label]
        calls = fake_conditions.call_count
        response = client.get(link.grid_url)
        assert response.status_code == 200
        _assert_one_request_per_spot(fake_conditions, targets, calls)
        controls = _controls(response.text, oob=True)
        assert _selected(controls[group]).grid_url == link.grid_url
        visited.append(link.grid_url)

    for link in controls["日付"]:
        calls = fake_conditions.call_count
        response = client.get(link.grid_url)
        assert response.status_code == 200
        _assert_one_request_per_spot(fake_conditions, targets, calls)
        rows = _rows(response.text)
        assert list(rows) == list(TARGET_NAMES)
        # 1 時間ごと・終日: 0〜23 時の 24 列
        assert [cell.hour for cell in rows["A堤防"]] == list(range(24))
        visited.append(link.grid_url)

    assert "date=2026-12-09&step=1&range=all" in " ".join(visited)
    assert "date=2026-12-12&step=1&range=all" in " ".join(visited)
    # 1 回目の一覧 ＋ 2 回の切り替え ＋ 4 日分 = 7 回の描画で、釣り場ごとに 7 回ずつ
    assert fake_conditions.call_count == 7 * len(targets)
    assert {(c.start_date.isoformat(), c.end_date.isoformat()) for c in fake_conditions.calls} == {
        WINDOW
    }
    assert _spots_snapshot(flow_app, client) == before


# --- 読み取り専用 -------------------------------------------------------------------------


def test_comparison_routes_are_get_only(flow_app: FastAPI, flow_client: TestClient) -> None:
    """既定の機能一覧のアプリで、/compare 配下のルートは GET だけ（1.6）。

    FastAPI 0.165 では ``app.routes`` が取り込んだルーターを展開しないため、比較機能が登録する
    ルーターの経路と、アプリ全体の OpenAPI の経路の両方で確かめ、HTTP でも GET 以外を拒否する。
    """
    feature_routes = [
        route
        for feature_router in COMPARISON_FEATURE.routers
        for route in feature_router.routes
        if isinstance(route, APIRoute)
    ]
    assert {route.path for route in feature_routes} == COMPARE_PATHS
    assert all(route.methods == {"GET"} for route in feature_routes)

    app_paths = {
        path: set(methods)
        for path, methods in flow_app.openapi()["paths"].items()
        if path.startswith("/compare")
    }
    assert app_paths == {path: {"get"} for path in COMPARE_PATHS}

    # 状態を変える HTTP メソッドは受け付けない
    for path in sorted(COMPARE_PATHS):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert flow_client.request(method, path).status_code == 405
