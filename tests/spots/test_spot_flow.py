"""釣り場の一連の操作と永続性の通しテスト（6.1）。

既定構成（``app.main.DEFAULT_FEATURES``）のアプリを一時ファイル SQLite で組み立て、HTTP で
登録 → 一覧表示 → 比較対象フラグ切り替え → 編集 → 削除 を順に実行する。各段階で一覧画面の内容と
他機能向けの読み取り関数（``list_spots`` / ``list_comparison_targets`` / ``get_spot``）の結果が
一致することを確認する（1.3, 4.1, 4.5, 5.2, 6.2, 7.2）。

あわせて、同じ DB ファイルでアプリを作り直しても釣り場が残ること（8.6）、別クライアントから最新の
一覧が見えること（4.6）、すべての釣り場画面のフッターに3出典が表示され認証なしで開けること
（8.2, 8.8）を確認する。
"""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from html import unescape
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.layout import REQUIRED_ATTRIBUTIONS
from app.spots import service
from app.spots.models import SpotDTO, SpotType

# --- ヘルパー ------------------------------------------------------------------------------


def build_default_app(settings: Settings) -> FastAPI:
    """``app.main.DEFAULT_FEATURES`` で組み立てた既定構成のアプリ。"""
    from app.main import DEFAULT_FEATURES

    return create_app(settings, DEFAULT_FEATURES)


@contextmanager
def running_client(settings: Settings) -> Iterator[tuple[FastAPI, TestClient]]:
    """既定構成のアプリを起動した TestClient（lifespan 実行）。終了時にエンジンを破棄する。"""
    app = build_default_app(settings)
    try:
        with TestClient(app) as client:
            yield app, client
    finally:
        app.state.engine.dispose()


@dataclass(frozen=True)
class ReadApiResult:
    """他機能向け読み取り関数の結果（新しいセッションで読む）。"""

    spots: list[SpotDTO]
    comparison_targets: list[SpotDTO]
    by_id: dict[int, SpotDTO | None]


def read_api(app: FastAPI, extra_ids: tuple[int, ...] = ()) -> ReadApiResult:
    """アプリ状態のセッションファクトリから新しいセッションを作り、公開読み取り関数を呼ぶ。"""
    session = app.state.session_factory()
    try:
        spots = service.list_spots(session)
        targets = service.list_comparison_targets(session)
        ids = {spot.id for spot in spots} | set(extra_ids)
        by_id = {spot_id: service.get_spot(session, spot_id) for spot_id in ids}
    finally:
        session.close()
    return ReadApiResult(spots=spots, comparison_targets=targets, by_id=by_id)


@dataclass(frozen=True)
class ListRow:
    """一覧画面の1行から読み取った表示内容。"""

    spot_id: int
    name: str
    type_label: str
    bearing: str
    is_comparison_target: bool
    tide_station: str


ROW_RE = re.compile(r'<tr id="spot-row-(\d+)">(.*?)</tr>', re.S)
TH_RE = re.compile(r'<th scope="row">(.*?)</th>', re.S)
TD_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
CHECKED_RE = re.compile(r"\schecked[\s>]")


def parse_row(spot_id: int, row_html: str) -> ListRow:
    name = TH_RE.search(row_html)
    assert name, f"id={spot_id} の行に名前がありません"
    tds = TD_RE.findall(row_html)
    assert len(tds) == 5, f"id={spot_id} の行の列数が想定外です: {len(tds)}"
    return ListRow(
        spot_id=spot_id,
        name=unescape(name.group(1).strip()),
        type_label=unescape(tds[0].strip()),
        bearing=unescape(tds[1].strip()),
        is_comparison_target=bool(CHECKED_RE.search(tds[2])),
        tide_station=unescape(tds[3].strip()),
    )


def list_rows(html: str) -> list[ListRow]:
    """一覧画面（または行の部分 HTML）の行を表示順に読み取る。"""
    return [parse_row(int(spot_id), body) for spot_id, body in ROW_RE.findall(html)]


def map_data_ids(html: str) -> list[int]:
    match = re.search(
        r'<script type="application/json" id="spot-map-data">(.*?)</script>', html, re.S
    )
    assert match, "地図用データの埋め込みがありません"
    return [item["id"] for item in json.loads(match.group(1))]


def expected_row(spot: SpotDTO) -> ListRow:
    """DTO から期待される一覧の表示内容（4.1）。"""
    return ListRow(
        spot_id=spot.id,
        name=spot.name,
        type_label=spot.spot_type.label_ja,
        bearing=f"{spot.sea_bearing_deg}°",
        is_comparison_target=spot.is_comparison_target,
        tide_station=spot.tide_station_override or "自動",
    )


def assert_list_matches_read_api(
    app: FastAPI, client: TestClient, extra_ids: tuple[int, ...] = ()
) -> tuple[list[ListRow], ReadApiResult]:
    """一覧画面の内容と他機能向け読み取り結果が一致することを確認する。"""
    response = client.get("/spots")
    assert response.status_code == 200
    html = response.text
    rows = list_rows(html)
    api = read_api(app, extra_ids)

    # 一覧は名前順で、list_spots と同じ釣り場・同じ順序・同じ属性（4.1, 7.1）
    assert [row.name for row in rows] == sorted(row.name for row in rows)
    assert rows == [expected_row(spot) for spot in api.spots]
    assert map_data_ids(html) == [spot.id for spot in api.spots]

    # 比較対象一覧は、一覧でチェックの付いた釣り場だけを同じ順序で返す（7.2）
    assert [spot.id for spot in api.comparison_targets] == [
        row.spot_id for row in rows if row.is_comparison_target
    ]
    assert api.comparison_targets == [spot for spot in api.spots if spot.is_comparison_target]

    # 識別子指定の1件取得は一覧と同じ内容を返す（7.3）
    for spot in api.spots:
        assert api.by_id[spot.id] == spot
    return rows, api


def spot_form(**overrides: str) -> dict[str, str]:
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


def register(client: TestClient, form: dict[str, str]) -> None:
    response = client.post("/spots", data=form, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/spots?notice=created"


def id_of(app: FastAPI, name: str) -> int:
    [spot] = [spot for spot in read_api(app).spots if spot.name == name]
    return spot.id


def footer(html: str) -> str:
    match = re.search(r'<footer class="site-footer">(.*?)</footer>', html, re.S)
    assert match, "共通フッターがありません"
    return match.group(1)


def assert_footer_has_required_attributions(html: str) -> None:
    """フッターに必須3出典（Open-Meteo のリンクと CC BY 4.0 を含む）が並ぶ（8.2）。"""
    text = footer(html)
    positions = [text.find(entry.text) for entry in REQUIRED_ATTRIBUTIONS]
    assert all(pos >= 0 for pos in positions), text
    assert positions == sorted(positions)
    assert "© OpenStreetMap contributors" in text
    assert '<a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a>' in text
    assert "CC BY 4.0" in text
    assert "出典：気象庁ホームページ（潮位表）を加工して作成" in text


def assert_opened_without_auth(response: httpx.Response) -> None:
    """ログインや利用者登録を求めずに画面が開ける（8.8）。"""
    assert response.status_code not in (401, 403)
    assert response.history == []  # ログイン画面などへのリダイレクトがない
    assert "www-authenticate" not in response.headers


# --- 通しテスト ----------------------------------------------------------------------------


def test_register_list_toggle_edit_delete_flow_matches_read_api(test_settings: Settings) -> None:
    with running_client(test_settings) as (app, client):
        # 0件から開始（8.5）
        rows, api = assert_list_matches_read_api(app, client)
        assert rows == [] and api.spots == []

        # 1. 登録 → 一覧表示（1.3, 4.1）
        register(
            client,
            spot_form(name="本牧海づり", memo="  朝マヅメ  ", tide_station_override="tk"),
        )
        register(
            client,
            spot_form(
                name="城ヶ島堤防",
                lat="35.13",
                lon="139.61",
                spot_type="rocky",
                sea_bearing_deg="200",
                is_comparison_target="",
            ),
        )
        created_list = client.get("/spots?notice=created").text
        assert "釣り場を登録しました。" in created_list
        rows, api = assert_list_matches_read_api(app, client)
        assert len(rows) == 2
        honmoku = id_of(app, "本牧海づり")
        jogashima = id_of(app, "城ヶ島堤防")
        assert api.by_id[honmoku] == SpotDTO(
            id=honmoku,
            name="本牧海づり",
            lat=35.13,
            lon=139.61,
            spot_type=SpotType.BREAKWATER,
            sea_bearing_deg=180,
            memo="朝マヅメ",
            is_comparison_target=True,
            tide_station_override="TK",
        )
        assert api.by_id[jogashima].is_comparison_target is False
        assert [spot.id for spot in api.comparison_targets] == [honmoku]

        # 2. 比較対象フラグの切り替え（目標値）: 行の部分 HTML が返り、保存される（4.5, 7.2）
        response = client.post(f"/spots/{honmoku}/comparison-target", data={"value": "false"})
        assert response.status_code == 200
        [partial_row] = list_rows(response.text)
        assert partial_row.spot_id == honmoku and partial_row.is_comparison_target is False
        rows, api = assert_list_matches_read_api(app, client)
        assert api.comparison_targets == []

        response = client.post(f"/spots/{jogashima}/comparison-target", data={"value": "true"})
        assert response.status_code == 200
        [partial_row] = list_rows(response.text)
        assert partial_row.spot_id == jogashima and partial_row.is_comparison_target is True
        rows, api = assert_list_matches_read_api(app, client)
        assert [spot.id for spot in api.comparison_targets] == [jogashima]
        assert partial_row == next(row for row in rows if row.spot_id == jogashima)

        # 3. 編集（5.2）: 名前・種別・方位・フラグ・観測地点コードの変更が一覧と読み取りに反映される
        response = client.post(
            f"/spots/{honmoku}",
            data=spot_form(
                name="大黒海づり",
                lat="35.46",
                lon="139.68",
                spot_type="surf",
                sea_bearing_deg="90",
                memo="",
                is_comparison_target="on",
                tide_station_override="",
            ),
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/spots?notice=updated"
        assert "釣り場を更新しました。" in client.get(response.headers["location"]).text
        rows, api = assert_list_matches_read_api(app, client)
        assert [row.name for row in rows] == sorted(["大黒海づり", "城ヶ島堤防"])
        assert "本牧海づり" not in client.get("/spots").text
        assert api.by_id[honmoku] == SpotDTO(
            id=honmoku,
            name="大黒海づり",
            lat=35.46,
            lon=139.68,
            spot_type=SpotType.SURF,
            sea_bearing_deg=90,
            memo=None,
            is_comparison_target=True,
            tide_station_override=None,
        )
        # 編集でフラグを有効にしたので、2件とも比較対象（名前順）
        assert [spot.id for spot in api.comparison_targets] == [spot.id for spot in api.spots]
        assert {spot.id for spot in api.comparison_targets} == {honmoku, jogashima}

        # 4. 削除（6.2）: 一覧の再読込指示が返り、一覧・地図・読み取り結果から消える
        response = client.delete(f"/spots/{jogashima}")
        assert response.status_code == 200
        assert response.headers["HX-Redirect"] == "/spots?notice=deleted"
        assert "釣り場を削除しました。" in client.get(response.headers["HX-Redirect"]).text
        rows, api = assert_list_matches_read_api(app, client, extra_ids=(jogashima,))
        assert [row.spot_id for row in rows] == [honmoku]
        assert api.by_id[jogashima] is None
        assert [spot.id for spot in api.comparison_targets] == [honmoku]
        assert "城ヶ島堤防" not in client.get("/spots").text


def test_spots_persist_after_recreating_app_with_same_db_file(
    test_settings: Settings, db_path: Path
) -> None:
    with running_client(test_settings) as (app, client):
        register(client, spot_form(name="城ヶ島堤防", tide_station_override="mi"))
        register(client, spot_form(name="本牧海づり", is_comparison_target=""))
        before_rows, before = assert_list_matches_read_api(app, client)
    assert db_path.is_file()

    # 同じ DB ファイルでアプリを作り直す（サーバー再起動に相当、8.6）
    with running_client(test_settings) as (app, client):
        after_rows, after = assert_list_matches_read_api(app, client)

    assert len(after.spots) == 2
    assert after_rows == before_rows
    assert after.spots == before.spots
    assert after.comparison_targets == before.comparison_targets


def test_other_client_sees_latest_list(test_settings: Settings) -> None:
    """別の利用者（別アプリ・別クライアント、同じ DB）が変更後の一覧を見られる（4.6）。"""
    with (
        running_client(test_settings) as (app_a, client_a),
        running_client(test_settings) as (app_b, client_b),
    ):
        # A が登録 → B の一覧に出る
        register(client_a, spot_form(name="城ヶ島堤防"))
        rows_b, _ = assert_list_matches_read_api(app_b, client_b)
        assert [row.name for row in rows_b] == ["城ヶ島堤防"]
        spot_id = rows_b[0].spot_id

        # B が一覧を開いた後に A が編集 → B が開き直すと変更後の内容
        response = client_a.post(
            f"/spots/{spot_id}",
            data=spot_form(name="城ヶ島西堤防", sea_bearing_deg="270", is_comparison_target=""),
            follow_redirects=False,
        )
        assert response.status_code == 303
        rows_b, api_b = assert_list_matches_read_api(app_b, client_b)
        assert [(row.name, row.bearing) for row in rows_b] == [("城ヶ島西堤防", "270°")]
        assert api_b.comparison_targets == []

        # A がフラグを切り替え → B に反映
        assert (
            client_a.post(f"/spots/{spot_id}/comparison-target", data={"value": "true"}).status_code
            == 200
        )
        rows_b, _ = assert_list_matches_read_api(app_b, client_b)
        assert rows_b[0].is_comparison_target is True

        # B が削除 → A の一覧から消える
        assert client_b.delete(f"/spots/{spot_id}").headers["HX-Redirect"] == (
            "/spots?notice=deleted"
        )
        rows_a, api_a = assert_list_matches_read_api(app_a, client_a, extra_ids=(spot_id,))
        assert rows_a == []
        assert api_a.by_id[spot_id] is None


def test_every_spots_screen_shows_attributions_and_opens_without_auth(
    test_settings: Settings,
) -> None:
    with running_client(test_settings) as (app, client):
        empty_list = client.get("/spots")
        register(client, spot_form(name="城ヶ島堤防"))
        spot_id = id_of(app, "城ヶ島堤防")

        screens = {
            "一覧（0件）": (empty_list, 200),
            "一覧": (client.get("/spots"), 200),
            "一覧（通知付き）": (client.get("/spots?notice=created"), 200),
            "新規登録": (client.get("/spots/new"), 200),
            "編集": (client.get(f"/spots/{spot_id}/edit"), 200),
            "釣り場の404": (client.get("/spots/999999/edit"), 404),
            "未定義パスの404": (
                client.get("/spots/no/such/page", headers={"Accept": "text/html"}),
                404,
            ),
        }
        for label, (response, status) in screens.items():
            assert response.status_code == status, label
            assert "text/html" in response.headers["content-type"], label
            assert_opened_without_auth(response)
            assert_footer_has_required_attributions(response.text)

        assert "釣り場が見つかりません" in screens["釣り場の404"][0].text

        # トップページも認証なしで一覧に到達する（8.7, 8.8）
        top = client.get("/")
        assert top.status_code == 200
        assert top.url.path == "/spots"
        assert_footer_has_required_attributions(top.text)
