"""SpotsRouter の HTTP テスト（TestClient）。

4.2 の対象: 一覧画面（GET /spots）。要件 4.1, 4.2, 4.4, 4.6。
アプリは釣り場ルーターと地図スクリプトの静的配信を持つテスト用の機能モジュールで組み立てる
（本番の ``SPOTS_FEATURE`` と ``app/main.py`` への組み込みは 5.1 で行う）。
"""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.db import session_scope
from app.core.features import FeatureModule, StaticMount
from app.core.layout import NavItem
from app.spots import service
from app.spots.models import SpotDTO, SpotType
from app.spots.router import NOTICE_MESSAGES, router
from app.spots.schemas import SpotInput

SPOTS_STATIC_DIR = Path(__file__).resolve().parents[2] / "app" / "spots" / "static"

LEAFLET_CSS = (
    '<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"'
    ' integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="anonymous">'
)
LEAFLET_JS = (
    '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"'
    ' integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin="anonymous">'
    "</script>"
)
SPOT_MAP_JS = '<script src="/static/spots/spot_map.js"></script>'


# --- フィクスチャ・ヘルパー ----------------------------------------------------------------


@pytest.fixture
def spots_app(test_settings: Settings) -> Iterator[FastAPI]:
    """釣り場ルーターと ``/static/spots`` を持つテスト用機能モジュールで組み立てたアプリ。"""
    feature = FeatureModule(
        name="spots",
        routers=(router,),
        static_mounts=(StaticMount("/static/spots", SPOTS_STATIC_DIR, "spots-static"),),
        nav_items=(NavItem("釣り場", "/spots", 10),),
    )
    app = create_app(test_settings, [feature])
    try:
        yield app
    finally:
        app.state.engine.dispose()


@pytest.fixture
def spots_client(spots_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(spots_app) as test_client:
        yield test_client


def add_spot(app: FastAPI, **overrides: Any) -> SpotDTO:
    values: dict[str, Any] = {
        "name": "城ヶ島堤防",
        "lat": 35.13,
        "lon": 139.61,
        "spot_type": SpotType.BREAKWATER,
        "sea_bearing_deg": 180,
        "memo": None,
        "is_comparison_target": True,
        "tide_station_override": None,
    }
    values.update(overrides)
    with session_scope(app.state.session_factory) as session:
        return service.create_spot(session, SpotInput(**values))


def delete_spot(app: FastAPI, spot_id: int) -> None:
    with session_scope(app.state.session_factory) as session:
        service.delete_spot(session, spot_id)


def tbody(html: str) -> str:
    match = re.search(r"<tbody[^>]*>(.*?)</tbody>", html, re.S)
    assert match, "一覧の表（tbody）がありません"
    return match.group(1)


def rows(html: str) -> list[str]:
    return re.findall(r"<tr\b[^>]*>.*?</tr>", tbody(html), re.S)


def row_for(html: str, spot_id: int) -> str:
    for row in rows(html):
        if f'id="spot-row-{spot_id}"' in row:
            return row
    raise AssertionError(f"id={spot_id} の行がありません")


def map_data(html: str) -> list[dict[str, Any]]:
    match = re.search(
        r'<script type="application/json" id="spot-map-data">(.*?)</script>', html, re.S
    )
    assert match, "地図用データの埋め込みがありません"
    return json.loads(match.group(1))


def status_region(html: str) -> str:
    match = re.search(r'<div[^>]*role="status"[^>]*>(.*?)</div>', html, re.S)
    assert match, 'role="status" の通知領域がありません'
    return match.group(1)


# --- 一覧（4.1, 4.6） ----------------------------------------------------------------------


def test_list_page_renders_with_common_layout(spots_client: TestClient) -> None:
    response = spots_client.get("/spots")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "<h1>釣り場一覧</h1>" in html
    assert '<a href="/spots" aria-current="page">釣り場</a>' in html
    assert "© OpenStreetMap contributors" in html  # 共通フッター
    assert '<a class="button" href="/spots/new">' in html  # 新規登録ボタン


def test_list_shows_all_spots_ordered_by_name(spots_app: FastAPI, spots_client: TestClient) -> None:
    add_spot(spots_app, name="うみかぜ公園")
    add_spot(spots_app, name="あおい磯", spot_type=SpotType.ROCKY)
    add_spot(spots_app, name="いそべサーフ", spot_type=SpotType.SURF)

    html = spots_client.get("/spots").text

    names = [name for row in rows(html) for name in re.findall(r'<th scope="row">(.*?)</th>', row)]
    assert names == ["あおい磯", "いそべサーフ", "うみかぜ公園"]


def test_list_row_shows_all_columns(spots_app: FastAPI, spots_client: TestClient) -> None:
    spot = add_spot(
        spots_app,
        name="三崎磯",
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=225,
        tide_station_override="MI",
        is_comparison_target=True,
    )
    other = add_spot(spots_app, name="本牧堤防", sea_bearing_deg=0, is_comparison_target=False)

    html = spots_client.get("/spots").text

    row = row_for(html, spot.id)
    assert '<th scope="row">三崎磯</th>' in row
    assert "<td>磯</td>" in row  # 種別の日本語表記
    assert "<td>225°</td>" in row  # 海側の方位
    assert "<td>MI</td>" in row  # 観測地点コード（上書きがある場合）
    assert f'href="/spots/{spot.id}/edit"' in row  # 編集リンク
    # 比較対象チェックボックス（チェック済み、目標値 false を送る）
    assert 'type="checkbox"' in row
    assert " checked" in row
    assert f'hx-post="/spots/{spot.id}/comparison-target"' in row
    assert 'hx-vals=\'{"value": "false"}\'' in row
    # 削除ボタン（送信前の確認付き）
    assert f'hx-delete="/spots/{spot.id}"' in row
    assert 'hx-confirm="「三崎磯」を削除しますか？"' in row

    other_row = row_for(html, other.id)
    assert "<td>堤防</td>" in other_row
    assert "<td>0°</td>" in other_row
    assert " checked" not in other_row
    assert 'hx-vals=\'{"value": "true"}\'' in other_row
    assert "MI" not in other_row  # 上書きなしの観測地点コードは表示しない


def test_list_has_accessible_table_headers(spots_app: FastAPI, spots_client: TestClient) -> None:
    add_spot(spots_app)

    html = spots_client.get("/spots").text

    assert "<caption" in html
    for header in ["名前", "種別", "海側の方位", "比較対象", "観測地点コード", "操作"]:
        assert f'<th scope="col">{header}</th>' in html


def test_list_escapes_user_input(spots_app: FastAPI, spots_client: TestClient) -> None:
    add_spot(spots_app, name="<b>危険</b>")

    html = spots_client.get("/spots").text

    assert "<b>危険</b>" not in html
    assert "&lt;b&gt;危険&lt;/b&gt;" in html
    assert map_data(html)[0]["name"] == "<b>危険</b>"


def test_list_reflects_latest_changes_on_each_request(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    first = add_spot(spots_app, name="一号堤防")
    assert "一号堤防" in spots_client.get("/spots").text

    # 別の利用者が登録・削除した後に開くと変更後の内容が表示される（4.6）
    add_spot(spots_app, name="二号堤防")
    delete_spot(spots_app, first.id)
    with TestClient(spots_app) as other_client:
        html = other_client.get("/spots").text

    assert "二号堤防" in html
    assert "一号堤防" not in html


# --- 地図（4.2） ---------------------------------------------------------------------------


def test_list_loads_leaflet_then_spot_map_script_in_head(spots_client: TestClient) -> None:
    html = spots_client.get("/spots").text
    head = html.split("</head>", 1)[0]

    assert LEAFLET_CSS in head
    assert LEAFLET_JS in head
    assert SPOT_MAP_JS in head
    assert head.index(LEAFLET_JS) < head.index(SPOT_MAP_JS)


def test_list_embeds_map_data_and_initializes_list_map(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    b = add_spot(
        spots_app, name="Bサーフ", lat=34.5, lon=138.25, spot_type=SpotType.SURF, sea_bearing_deg=90
    )
    a = add_spot(spots_app, name="A堤防", lat=35.13, lon=139.61, sea_bearing_deg=180)

    html = spots_client.get("/spots").text

    assert map_data(html) == [
        {
            "id": a.id,
            "name": "A堤防",
            "lat": 35.13,
            "lon": 139.61,
            "spot_type_label": "堤防",
            "sea_bearing_deg": 180,
            "edit_url": f"/spots/{a.id}/edit",
        },
        {
            "id": b.id,
            "name": "Bサーフ",
            "lat": 34.5,
            "lon": 138.25,
            "spot_type_label": "サーフ",
            "sea_bearing_deg": 90,
            "edit_url": f"/spots/{b.id}/edit",
        },
    ]
    assert 'id="spot-list-map"' in html
    assert 'SpotMap.initSpotListMap("spot-list-map"' in html
    assert 'document.getElementById("spot-map-data").textContent' in html


def test_spot_map_script_is_served(spots_client: TestClient) -> None:
    response = spots_client.get("/static/spots/spot_map.js")

    assert response.status_code == 200
    assert "initSpotListMap" in response.text


# --- 空状態（4.4） -------------------------------------------------------------------------


def test_empty_list_shows_guidance_and_link_to_new_form(spots_client: TestClient) -> None:
    html = spots_client.get("/spots").text

    assert "釣り場はまだ登録されていません" in html
    assert re.search(r'<p class="empty-state">.*?<a href="/spots/new">', html, re.S)
    assert "<tbody" not in html  # 表は描画しない
    # 地図は 0 件でも表示し、日本全体を表示する（spot_map.js が 0 件なら日本全体を表示する）
    assert 'id="spot-list-map"' in html
    assert map_data(html) == []


def test_non_empty_list_hides_empty_state(spots_app: FastAPI, spots_client: TestClient) -> None:
    add_spot(spots_app)

    html = spots_client.get("/spots").text

    assert "釣り場はまだ登録されていません" not in html


# --- 通知（固定キーのみ） -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("notice", "message"),
    [
        ("created", "釣り場を登録しました。"),
        ("updated", "釣り場を更新しました。"),
        ("deleted", "釣り場を削除しました。"),
        ("not_found", "釣り場が見つかりませんでした（他の利用者が削除した可能性があります）。"),
    ],
)
def test_list_shows_fixed_notice(spots_client: TestClient, notice: str, message: str) -> None:
    assert NOTICE_MESSAGES[notice] == message

    html = spots_client.get("/spots", params={"notice": notice}).text

    assert message in status_region(html)


@pytest.mark.parametrize("notice", ["", "unknown", "<script>alert(1)</script>", "CREATED"])
def test_list_ignores_unknown_notice(spots_client: TestClient, notice: str) -> None:
    response = spots_client.get("/spots", params={"notice": notice})

    assert response.status_code == 200
    region = status_region(response.text)
    assert region.strip() == ""
    assert "alert(1)" not in response.text
    for message in NOTICE_MESSAGES.values():
        assert message not in response.text


def test_list_without_notice_has_empty_status_region(spots_client: TestClient) -> None:
    html = spots_client.get("/spots").text

    assert status_region(html).strip() == ""
