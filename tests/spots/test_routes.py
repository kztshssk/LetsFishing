"""SpotsRouter の HTTP テスト（TestClient）。

4.2 の対象: 一覧画面（GET /spots）。要件 4.1, 4.2, 4.4, 4.6。
アプリは釣り場ルーターと地図スクリプトの静的配信を持つテスト用の機能モジュールで組み立てる
（本番の ``SPOTS_FEATURE`` と ``app/main.py`` への組み込みは 5.1 で行う）。
"""

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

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


# ===========================================================================================
# 4.3 新規登録・編集画面とフォーム送信（1.3〜1.8, 2.2, 2.9, 3.2, 5.1〜5.5）
# ===========================================================================================

BEARING_HELP = "岸から海を向いた方角。北=0°、東=90°、南=180°、西=270°。例: 南に開けた海岸は180°"
TIDE_STATION_HELP = "通常は空欄。空欄なら最寄りの観測地点が自動で使われます"
SAVE_FAILED_MESSAGE = "保存できませんでした。時間をおいて再度お試しください"
SPOT_NOT_FOUND_MESSAGE = "釣り場が見つかりません"
DUPLICATE_NAME_MESSAGE = "同じ名前の釣り場が既に登録されています"


def valid_form(**overrides: str) -> dict[str, str]:
    values = {
        "name": "城ヶ島堤防",
        "lat": "35.13",
        "lon": "139.61",
        "spot_type": "breakwater",
        "sea_bearing_deg": "180",
        "memo": "",
        "is_comparison_target": "on",
        "tide_station_override": "",
    }
    values.update(overrides)
    return values


def all_spots(app: FastAPI) -> list[SpotDTO]:
    with session_scope(app.state.session_factory) as session:
        return service.list_spots(session)


def get_spot(app: FastAPI, spot_id: int) -> SpotDTO | None:
    with session_scope(app.state.session_factory) as session:
        return service.get_spot(session, spot_id)


def input_tag(html: str, element_id: str) -> str:
    match = re.search(rf'<input\b[^>]*\bid="{re.escape(element_id)}"[^>]*>', html, re.S)
    assert match, f'id="{element_id}" の入力欄がありません'
    return match.group(0)


def textarea_content(html: str, element_id: str) -> str:
    pattern = rf'<textarea\b[^>]*\bid="{re.escape(element_id)}"[^>]*>(.*?)</textarea>'
    match = re.search(pattern, html, re.S)
    assert match, f'id="{element_id}" のテキストエリアがありません'
    return match.group(1)


def form_tag(html: str) -> str:
    match = re.search(r'<form\b[^>]*class="spot-form"[^>]*>', html, re.S)
    assert match, "釣り場フォームがありません"
    return match.group(0)


def error_summary(html: str) -> str:
    match = re.search(r'<div[^>]*id="form-error-summary"[^>]*>.*?</div>', html, re.S)
    assert match, "全体のエラー表示領域がありません"
    return match.group(0)


def field_error(html: str, field: str) -> str:
    match = re.search(rf'<p[^>]*id="{field}-error"[^>]*>(.*?)</p>', html, re.S)
    assert match, f"{field} のエラー表示がありません"
    return match.group(1)


def assert_field_error(html: str, field: str, message: str, input_id: str) -> None:
    """フィールド別エラーが表示され、入力欄と aria-describedby / aria-invalid で結び付いている。"""
    assert message in field_error(html, field)
    tag = input_tag(html, input_id)
    assert 'aria-invalid="true"' in tag
    described = re.search(r'aria-describedby="([^"]*)"', tag)
    assert described, f"{input_id} に aria-describedby がありません"
    assert f"{field}-error" in described.group(1).split()


# --- 新規画面（1.4, 1.5, 3.2） -------------------------------------------------------------


def test_new_form_renders_all_fields(spots_client: TestClient) -> None:
    response = spots_client.get("/spots/new")

    assert response.status_code == 200
    html = response.text
    assert "<h1>釣り場を登録</h1>" in html
    assert '<a href="/spots" aria-current="page">釣り場</a>' in html  # 共通レイアウトのナビ
    assert "© OpenStreetMap contributors" in html  # 共通フッター

    form = form_tag(html)
    assert 'method="post"' in form
    assert 'action="/spots"' in form

    # 地図と読み取り専用の緯度経度（hidden ではなく readonly の入力欄）
    assert 'id="spot-form-map"' in html
    for coord in ("lat", "lon"):
        tag = input_tag(html, coord)
        assert f'name="{coord}"' in tag
        assert "readonly" in tag
        assert 'type="hidden"' not in tag
        assert 'value=""' in tag
        assert f'<label for="{coord}">' in html

    # 名前（必須）
    name = input_tag(html, "name")
    assert 'name="name"' in name
    assert "required" in name
    assert 'maxlength="50"' in name
    assert '<label for="name">' in html

    # 種別の3択（1.4）
    for value, label in (("breakwater", "堤防"), ("rocky", "磯"), ("surf", "サーフ")):
        tag = input_tag(html, f"spot_type-{value}")
        assert 'type="radio"' in tag
        assert 'name="spot_type"' in tag
        assert f'value="{value}"' in tag
        assert f'<label for="spot_type-{value}">{label}</label>' in html
    assert len(re.findall(r'name="spot_type"', html)) == 3

    # 方位の数値入力と説明（3.2）、「地図で方位を指定」ボタン
    bearing = input_tag(html, "sea_bearing_deg")
    assert 'type="number"' in bearing
    assert 'min="0"' in bearing
    assert 'max="359"' in bearing
    assert 'step="1"' in bearing
    assert "sea_bearing_deg-help" in bearing
    assert BEARING_HELP in html
    pick = re.search(r'<button[^>]*id="pick-bearing"[^>]*>(.*?)</button>', html, re.S)
    assert pick and pick.group(1).strip() == "地図で方位を指定"
    assert 'type="button"' in pick.group(0)
    assert re.search(r'<p[^>]*id="map-guidance"[^>]*hidden', html)

    # メモ
    assert textarea_content(html, "memo") == ""
    assert '<label for="memo">' in html

    # 比較対象（新規時はチェック済み、1.5）
    target = input_tag(html, "is_comparison_target")
    assert 'type="checkbox"' in target
    assert "checked" in target

    # 観測地点コード（通常は空欄でよい旨の説明）
    code = input_tag(html, "tide_station_override")
    assert 'value=""' in code
    assert "tide_station_override-help" in code
    assert TIDE_STATION_HELP in html

    # 初期表示ではエラーを出さない
    assert 'aria-invalid="true"' not in html.split("</head>", 1)[1]
    assert 'id="form-error-summary"' not in html


def test_new_form_loads_map_scripts_and_initializes_form_map(spots_client: TestClient) -> None:
    html = spots_client.get("/spots/new").text
    head = html.split("</head>", 1)[0]

    assert LEAFLET_CSS in head
    assert LEAFLET_JS in head
    assert SPOT_MAP_JS in head
    assert head.index(LEAFLET_JS) < head.index(SPOT_MAP_JS)
    assert "SpotMap.initSpotFormMap(" in html


# --- 登録（1.3, 1.5〜1.7） -----------------------------------------------------------------


def test_create_redirects_to_list_with_notice_and_shows_spot(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    response = spots_client.post(
        "/spots",
        data=valid_form(memo="  朝マヅメが良い  ", tide_station_override="mi"),
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/spots?notice=created"

    [spot] = all_spots(spots_app)
    assert spot.name == "城ヶ島堤防"
    assert (spot.lat, spot.lon) == (35.13, 139.61)
    assert spot.spot_type is SpotType.BREAKWATER
    assert spot.sea_bearing_deg == 180
    assert spot.memo == "朝マヅメが良い"  # 1.6
    assert spot.is_comparison_target is True
    assert spot.tide_station_override == "MI"  # 1.7 英大文字に揃える

    html = spots_client.get(response.headers["location"]).text
    assert "城ヶ島堤防" in html
    assert "釣り場を登録しました。" in status_region(html)


def test_create_follow_redirect_shows_list(spots_client: TestClient) -> None:
    response = spots_client.post("/spots", data=valid_form(name="本牧海づり"))

    assert response.status_code == 200
    assert "<h1>釣り場一覧</h1>" in response.text
    assert "本牧海づり" in response.text


def test_create_without_comparison_checkbox_saves_false(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    form = valid_form()
    del form["is_comparison_target"]  # 未チェックのチェックボックスは送信されない

    response = spots_client.post("/spots", data=form, follow_redirects=False)

    assert response.status_code == 303
    [spot] = all_spots(spots_app)
    assert spot.is_comparison_target is False


# --- 検証エラー（2.1〜2.9） ----------------------------------------------------------------


def test_create_validation_error_rerenders_with_all_errors_and_values(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    form = valid_form(
        name="",
        lat="50.0",
        lon="139.61",
        spot_type="pier",
        sea_bearing_deg="12.5",
        memo="あ" * 1001,
        tide_station_override="TOK",
    )
    del form["is_comparison_target"]

    response = spots_client.post("/spots", data=form)

    assert response.status_code == 422
    html = response.text
    assert all_spots(spots_app) == []  # 保存しない

    assert_field_error(html, "name", "名前を入力してください", "name")
    assert_field_error(
        html, "location", "日本周辺（緯度20〜46度、経度122〜154度）の範囲外です", "lat"
    )
    assert_field_error(html, "spot_type", "種別を", "spot_type-breakwater")
    assert_field_error(html, "sea_bearing_deg", "0〜359の整数", "sea_bearing_deg")
    assert "メモは1000文字以内で入力してください" in field_error(html, "memo")
    assert_field_error(
        html,
        "tide_station_override",
        "観測地点コードは英数字2文字で入力してください",
        "tide_station_override",
    )

    # 全体のエラー表示（role="alert"、各項目への導線）
    summary = error_summary(html)
    assert 'role="alert"' in summary
    for anchor in (
        "#name",
        "#lat",
        "#spot_type-breakwater",
        "#sea_bearing_deg",
        "#memo",
        "#tide_station_override",
    ):
        assert f'href="{anchor}"' in summary

    # 入力値を保持（2.9）。緯度経度はマーカー復元に使われる
    assert 'value="50.0"' in input_tag(html, "lat")
    assert 'value="139.61"' in input_tag(html, "lon")
    assert 'value="12.5"' in input_tag(html, "sea_bearing_deg")
    assert textarea_content(html, "memo") == "あ" * 1001
    assert 'value="TOK"' in input_tag(html, "tide_station_override")
    assert "checked" not in input_tag(html, "is_comparison_target")  # 未チェックのまま
    assert 'action="/spots"' in form_tag(html)
    assert "SpotMap.initSpotFormMap(" in html


def test_create_validation_error_keeps_selected_type_and_name(spots_client: TestClient) -> None:
    response = spots_client.post(
        "/spots", data=valid_form(name="三崎磯", spot_type="rocky", lat="", lon="")
    )

    assert response.status_code == 422
    html = response.text
    assert_field_error(html, "location", "地図をクリックして位置を指定してください", "lat")
    assert 'value="三崎磯"' in input_tag(html, "name")
    assert "checked" in input_tag(html, "spot_type-rocky")
    assert "checked" not in input_tag(html, "spot_type-breakwater")
    assert "checked" in input_tag(html, "is_comparison_target")
    assert 'aria-invalid="true"' not in input_tag(html, "name")


def test_create_duplicate_name_rerenders_with_name_error(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    add_spot(spots_app, name="城ヶ島堤防")

    response = spots_client.post(
        "/spots", data=valid_form(name="  城ヶ島堤防 ", sea_bearing_deg="90", memo="二件目")
    )

    assert response.status_code == 422
    html = response.text
    assert_field_error(html, "name", DUPLICATE_NAME_MESSAGE, "name")
    assert DUPLICATE_NAME_MESSAGE in error_summary(html)
    assert 'value="  城ヶ島堤防 "' in input_tag(html, "name")
    assert 'value="90"' in input_tag(html, "sea_bearing_deg")
    assert textarea_content(html, "memo") == "二件目"
    assert len(all_spots(spots_app)) == 1


def test_form_escapes_user_input(spots_client: TestClient) -> None:
    response = spots_client.post(
        "/spots", data=valid_form(name='"><script>alert(1)</script>', lat="")
    )

    assert response.status_code == 422
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;" in response.text


# --- 保存失敗（1.8） -----------------------------------------------------------------------


def _raise_operational_error(*args: Any, **kwargs: Any) -> Any:
    raise OperationalError("INSERT INTO spots ...", {}, Exception("database is locked"))


def _db_error_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.levelno >= logging.ERROR
        and r.name.startswith("app.")
        and r.exc_info is not None
        and isinstance(r.exc_info[1], OperationalError)
    ]


def test_create_db_failure_rerenders_with_message_and_logs(
    spots_app: FastAPI,
    spots_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(service, "create_spot", _raise_operational_error)

    with caplog.at_level(logging.ERROR, logger="app"):
        response = spots_client.post("/spots", data=valid_form(memo="保持されるメモ"))

    assert response.status_code == 500
    html = response.text
    summary = error_summary(html)
    assert SAVE_FAILED_MESSAGE in summary
    assert 'role="alert"' in summary
    assert 'value="城ヶ島堤防"' in input_tag(html, "name")
    assert 'value="35.13"' in input_tag(html, "lat")
    assert textarea_content(html, "memo") == "保持されるメモ"
    assert _db_error_records(caplog), "DB 障害が app.* ロガーに記録されていません"


# --- 編集画面（5.1） -----------------------------------------------------------------------


def test_edit_form_shows_current_values(spots_app: FastAPI, spots_client: TestClient) -> None:
    spot = add_spot(
        spots_app,
        name="三崎磯",
        lat=35.14,
        lon=139.62,
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=225,
        memo="足場注意",
        is_comparison_target=False,
        tide_station_override="MI",
    )

    response = spots_client.get(f"/spots/{spot.id}/edit")

    assert response.status_code == 200
    html = response.text
    assert "<h1>釣り場を編集</h1>" in html
    assert f'action="/spots/{spot.id}"' in form_tag(html)
    assert 'value="三崎磯"' in input_tag(html, "name")
    assert 'value="35.14"' in input_tag(html, "lat")
    assert 'value="139.62"' in input_tag(html, "lon")
    assert "checked" in input_tag(html, "spot_type-rocky")
    assert "checked" not in input_tag(html, "spot_type-breakwater")
    assert 'value="225"' in input_tag(html, "sea_bearing_deg")
    assert textarea_content(html, "memo") == "足場注意"
    assert "checked" not in input_tag(html, "is_comparison_target")
    assert 'value="MI"' in input_tag(html, "tide_station_override")
    assert "SpotMap.initSpotFormMap(" in html
    assert 'aria-invalid="true"' not in html.split("</head>", 1)[1]


def test_edit_form_for_spot_without_optional_values(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, memo=None, tide_station_override=None, is_comparison_target=True)

    html = spots_client.get(f"/spots/{spot.id}/edit").text

    assert textarea_content(html, "memo") == ""
    assert 'value=""' in input_tag(html, "tide_station_override")
    assert "None" not in input_tag(html, "tide_station_override")
    assert "checked" in input_tag(html, "is_comparison_target")


def test_edit_form_for_missing_spot_returns_404(spots_client: TestClient) -> None:
    response = spots_client.get("/spots/9999/edit")

    assert response.status_code == 404
    html = response.text
    assert f"<h1>{SPOT_NOT_FOUND_MESSAGE}</h1>" in html
    assert "© OpenStreetMap contributors" in html  # 共通レイアウト
    # 一覧への導線: ナビ「釣り場」（/spots）と、一覧へリダイレクトするトップへのリンク
    assert '<a href="/spots"' in html
    assert 'href="/"' in html


# --- 更新（5.2〜5.5） ----------------------------------------------------------------------


def test_update_redirects_with_notice_and_saves_changes(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, name="旧名堤防")

    response = spots_client.post(
        f"/spots/{spot.id}",
        data=valid_form(name="新名堤防", spot_type="surf", sea_bearing_deg="270", memo="更新"),
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/spots?notice=updated"
    updated = get_spot(spots_app, spot.id)
    assert updated is not None
    assert updated.name == "新名堤防"
    assert updated.spot_type is SpotType.SURF
    assert updated.sea_bearing_deg == 270
    assert updated.memo == "更新"

    html = spots_client.get(response.headers["location"]).text
    assert "新名堤防" in html
    assert "旧名堤防" not in html
    assert "釣り場を更新しました。" in status_region(html)


def test_update_with_empty_tide_station_clears_override(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, tide_station_override="MI")

    response = spots_client.post(
        f"/spots/{spot.id}", data=valid_form(tide_station_override=""), follow_redirects=False
    )

    assert response.status_code == 303
    updated = get_spot(spots_app, spot.id)
    assert updated is not None
    assert updated.tide_station_override is None  # 5.3


def test_update_keeping_own_name_succeeds(spots_app: FastAPI, spots_client: TestClient) -> None:
    spot = add_spot(spots_app, name="城ヶ島堤防", sea_bearing_deg=180)

    response = spots_client.post(
        f"/spots/{spot.id}",
        data=valid_form(name="城ヶ島堤防", sea_bearing_deg="200"),
        follow_redirects=False,
    )

    assert response.status_code == 303  # 5.5
    updated = get_spot(spots_app, spot.id)
    assert updated is not None
    assert updated.sea_bearing_deg == 200


def test_update_to_other_spots_name_rerenders_with_name_error(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    add_spot(spots_app, name="本牧堤防")
    spot = add_spot(spots_app, name="城ヶ島堤防")

    response = spots_client.post(f"/spots/{spot.id}", data=valid_form(name="本牧堤防"))

    assert response.status_code == 422
    html = response.text
    assert_field_error(html, "name", DUPLICATE_NAME_MESSAGE, "name")
    assert f'action="/spots/{spot.id}"' in form_tag(html)
    current = get_spot(spots_app, spot.id)
    assert current is not None and current.name == "城ヶ島堤防"


def test_update_validation_error_rerenders_edit_form(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, sea_bearing_deg=180)

    response = spots_client.post(
        f"/spots/{spot.id}", data=valid_form(sea_bearing_deg="360", name="変更後")
    )

    assert response.status_code == 422
    html = response.text
    assert "<h1>釣り場を編集</h1>" in html
    assert f'action="/spots/{spot.id}"' in form_tag(html)
    assert_field_error(html, "sea_bearing_deg", "0〜359の整数", "sea_bearing_deg")
    assert 'value="360"' in input_tag(html, "sea_bearing_deg")
    assert 'value="変更後"' in input_tag(html, "name")
    current = get_spot(spots_app, spot.id)
    assert current is not None and current.sea_bearing_deg == 180  # 保存しない


def test_update_missing_spot_returns_404(spots_client: TestClient) -> None:
    response = spots_client.post("/spots/9999", data=valid_form(), follow_redirects=False)

    assert response.status_code == 404
    assert f"<h1>{SPOT_NOT_FOUND_MESSAGE}</h1>" in response.text
    assert 'href="/spots"' in response.text


def test_update_db_failure_rerenders_with_message_and_logs(
    spots_app: FastAPI,
    spots_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spot = add_spot(spots_app, name="城ヶ島堤防")
    monkeypatch.setattr(service, "update_spot", _raise_operational_error)

    with caplog.at_level(logging.ERROR, logger="app"):
        response = spots_client.post(f"/spots/{spot.id}", data=valid_form(name="変更後"))

    assert response.status_code == 500
    html = response.text
    assert SAVE_FAILED_MESSAGE in error_summary(html)
    assert f'action="/spots/{spot.id}"' in form_tag(html)
    assert 'value="変更後"' in input_tag(html, "name")
    assert _db_error_records(caplog), "DB 障害が app.* ロガーに記録されていません"


# --- 比較対象フラグの切り替え（4.5, 6.4） ---------------------------------------------------


def checkbox_tag(row_html: str) -> str:
    match = re.search(r'<input type="checkbox"[^>]*>', row_html, re.S)
    assert match, "比較対象のチェックボックスがありません"
    return match.group(0)


@pytest.mark.parametrize(
    ("initial", "value", "expected"),
    [(True, "false", False), (False, "true", True)],
)
def test_toggle_comparison_target_saves_value_and_returns_row_partial(
    spots_app: FastAPI,
    spots_client: TestClient,
    initial: bool,
    value: str,
    expected: bool,
) -> None:
    spot = add_spot(spots_app, is_comparison_target=initial)
    other = add_spot(spots_app, name="別の釣り場", is_comparison_target=initial)

    response = spots_client.post(f"/spots/{spot.id}/comparison-target", data={"value": value})

    assert response.status_code == 200
    html = response.text
    # 行の部分 HTML だけを返す（共通レイアウトや他の行は含まない）
    assert html.lstrip().startswith(f'<tr id="spot-row-{spot.id}">')
    assert html.count("<tr") == 1
    assert "<html" not in html
    assert "城ヶ島堤防" in html
    checkbox = checkbox_tag(html)
    assert (" checked" in checkbox) is expected
    next_value = "false" if expected else "true"
    assert f'hx-vals=\'{{"value": "{next_value}"}}\'' in checkbox
    assert f'hx-post="/spots/{spot.id}/comparison-target"' in checkbox

    saved = get_spot(spots_app, spot.id)
    assert saved is not None and saved.is_comparison_target is expected
    unchanged = get_spot(spots_app, other.id)
    assert unchanged is not None and unchanged.is_comparison_target is initial


def test_toggle_comparison_target_is_idempotent(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, is_comparison_target=True)

    for _ in range(2):
        response = spots_client.post(f"/spots/{spot.id}/comparison-target", data={"value": "false"})
        assert response.status_code == 200

    saved = get_spot(spots_app, spot.id)
    assert saved is not None and saved.is_comparison_target is False


def test_toggle_reflected_in_list(spots_app: FastAPI, spots_client: TestClient) -> None:
    spot = add_spot(spots_app, is_comparison_target=True)

    spots_client.post(f"/spots/{spot.id}/comparison-target", data={"value": "false"})

    row = row_for(spots_client.get("/spots").text, spot.id)
    assert " checked" not in checkbox_tag(row)


@pytest.mark.parametrize("data", [{}, {"value": ""}, {"value": "yes"}, {"value": "TRUE!"}])
def test_toggle_with_invalid_value_returns_422_and_does_not_save(
    spots_app: FastAPI, spots_client: TestClient, data: dict[str, str]
) -> None:
    spot = add_spot(spots_app, is_comparison_target=True)

    response = spots_client.post(f"/spots/{spot.id}/comparison-target", data=data)

    assert response.status_code == 422
    saved = get_spot(spots_app, spot.id)
    assert saved is not None and saved.is_comparison_target is True


def test_toggle_missing_spot_redirects_list_with_not_found(spots_client: TestClient) -> None:
    response = spots_client.post(
        "/spots/9999/comparison-target", data={"value": "true"}, follow_redirects=False
    )

    assert response.status_code == 404
    assert response.headers["HX-Redirect"] == "/spots?notice=not_found"


def test_toggle_deleted_spot_redirects_list_with_not_found(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app)
    delete_spot(spots_app, spot.id)  # 他の利用者が先に削除した

    response = spots_client.post(f"/spots/{spot.id}/comparison-target", data={"value": "false"})

    assert response.status_code == 404
    assert response.headers["HX-Redirect"] == "/spots?notice=not_found"
    assert NOTICE_MESSAGES["not_found"] in status_region(
        spots_client.get(response.headers["HX-Redirect"]).text
    )


def test_toggle_db_failure_returns_500_and_logs(
    spots_app: FastAPI,
    spots_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spot = add_spot(spots_app, is_comparison_target=True)
    monkeypatch.setattr(service, "set_comparison_target", _raise_operational_error)

    with caplog.at_level(logging.ERROR, logger="app"):
        response = spots_client.post(f"/spots/{spot.id}/comparison-target", data={"value": "false"})

    assert response.status_code == 500
    assert "HX-Redirect" not in response.headers
    assert _db_error_records(caplog), "DB 障害が app.* ロガーに記録されていません"


# --- 削除（6.1〜6.4） ----------------------------------------------------------------------


def test_delete_button_requires_confirmation(spots_app: FastAPI, spots_client: TestClient) -> None:
    spot = add_spot(spots_app, name="城ヶ島堤防")

    row = row_for(spots_client.get("/spots").text, spot.id)

    match = re.search(r"<button\b[^>]*>削除</button>", row, re.S)
    assert match, "削除ボタンがありません"
    button = match.group(0)
    assert f'hx-delete="/spots/{spot.id}"' in button
    # 取り消した場合は htmx がリクエストを送らない（6.3）
    assert 'hx-confirm="「城ヶ島堤防」を削除しますか？"' in button


def test_delete_removes_spot_and_redirects_list_with_notice(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app, name="城ヶ島堤防")
    other = add_spot(spots_app, name="別の釣り場")

    response = spots_client.delete(f"/spots/{spot.id}", follow_redirects=False)

    assert response.status_code == 200
    assert response.headers["HX-Redirect"] == "/spots?notice=deleted"
    assert get_spot(spots_app, spot.id) is None
    assert [s.id for s in all_spots(spots_app)] == [other.id]

    html = spots_client.get(response.headers["HX-Redirect"]).text
    assert NOTICE_MESSAGES["deleted"] in status_region(html)
    assert f'id="spot-row-{spot.id}"' not in html
    assert spot.id not in [item["id"] for item in map_data(html)]


def test_delete_missing_spot_redirects_list_with_not_found(spots_client: TestClient) -> None:
    response = spots_client.delete("/spots/9999", follow_redirects=False)

    assert response.status_code == 200
    assert response.headers["HX-Redirect"] == "/spots?notice=not_found"


def test_delete_twice_second_redirects_with_not_found(
    spots_app: FastAPI, spots_client: TestClient
) -> None:
    spot = add_spot(spots_app)

    first = spots_client.delete(f"/spots/{spot.id}")
    second = spots_client.delete(f"/spots/{spot.id}")

    assert first.headers["HX-Redirect"] == "/spots?notice=deleted"
    assert second.status_code == 200
    assert second.headers["HX-Redirect"] == "/spots?notice=not_found"


def test_delete_db_failure_returns_500_and_logs(
    spots_app: FastAPI,
    spots_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spot = add_spot(spots_app)
    monkeypatch.setattr(service, "delete_spot", _raise_operational_error)

    with caplog.at_level(logging.ERROR, logger="app"):
        response = spots_client.delete(f"/spots/{spot.id}")

    assert response.status_code == 500
    assert "HX-Redirect" not in response.headers
    assert get_spot(spots_app, spot.id) is not None
    assert _db_error_records(caplog), "DB 障害が app.* ロガーに記録されていません"
