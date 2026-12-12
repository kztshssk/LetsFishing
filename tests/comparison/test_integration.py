"""比較機能の結線の HTTP テスト（5.1）。要件 1.1, 1.5, 9.4, 9.5, 10.2。

既定の機能一覧（``app.main.DEFAULT_FEATURES``）で組み立てた実アプリを TestClient で起動する
（lifespan で ``init_db`` → spots / conditions / comparison の起動フック）。

- 釣り場: 実際の釣り場サービス（一時ファイルの SQLite）。登録と比較対象フラグの切り替えは
  釣り場画面の HTTP（``POST /spots``、``POST /spots/{id}/comparison-target``）で行う
- 条件データ: ``get_conditions_service`` を依存差し替えでフェイクにする（外部 API には接続しない）
- 時計: 比較側の ``get_clock`` とフェイクの条件データは同じ固定時計（2026-12-09 09:00 JST）
- 設定: 差し替えず、本番どおり ``get_comparison_config``（環境変数で読み込み元を決める）を使う。
  ``functools.cache`` のため、アプリを作り直すたびに ``cache_clear()`` する
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.comparison.config import (
    CONFIG_PATH_ENV,
    DEFAULT_CONFIG_PATH,
    ComparisonConfigError,
    get_comparison_config,
)
from app.comparison.feature import COMPARISON_FEATURE
from app.comparison.router import get_clock
from app.conditions.dependencies import get_conditions_service
from app.conditions.feature import CONDITIONS_FEATURE
from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.layout import REQUIRED_ATTRIBUTIONS
from app.spots import service as spot_service
from app.spots.feature import SPOTS_FEATURE

GRID_URL = "/compare/grid?date=2026-12-10&step=3&range=day"


def _build_default_app(settings: Settings, clock: Any, conditions: Any) -> FastAPI:
    """既定の機能一覧のアプリ。時計と条件データサービスだけを差し替える。"""
    from app.main import DEFAULT_FEATURES

    app = create_app(settings, DEFAULT_FEATURES)
    app.dependency_overrides[get_clock] = lambda: clock
    app.dependency_overrides[get_conditions_service] = lambda: conditions
    return app


@contextmanager
def _running(
    settings: Settings, clock: Any, conditions: Any
) -> Iterator[tuple[FastAPI, TestClient]]:
    """設定のキャッシュを消してからアプリを起動する（再起動で設定を読み直すのと同じ）。"""
    get_comparison_config.cache_clear()
    app = _build_default_app(settings, clock, conditions)
    try:
        with TestClient(app) as client:
            yield app, client
    finally:
        app.state.engine.dispose()
        get_comparison_config.cache_clear()


def _spot_form(name: str, lat: str, lon: str) -> dict[str, str]:
    return {
        "name": name,
        "lat": lat,
        "lon": lon,
        "spot_type": "breakwater",
        "sea_bearing_deg": "180",
        "memo": "",
        "is_comparison_target": "",
        "tide_station_override": "",
    }


def _register(client: TestClient, name: str, lat: str, lon: str) -> None:
    response = client.post("/spots", data=_spot_form(name, lat, lon), follow_redirects=False)
    assert response.status_code == 303


def _id_of(app: FastAPI, name: str) -> int:
    session = app.state.session_factory()
    try:
        [spot] = [spot for spot in spot_service.list_spots(session) if spot.name == name]
    finally:
        session.close()
    return spot.id


def _set_target(client: TestClient, spot_id: int, value: bool) -> None:
    response = client.post(
        f"/spots/{spot_id}/comparison-target", data={"value": "true" if value else "false"}
    )
    assert response.status_code == 200


def _nav_links(html: str) -> list[tuple[str, str]]:
    match = re.search(r'<nav class="site-nav".*?</nav>', html, re.S)
    assert match is not None, "共通レイアウトのナビがありません"
    return re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', match.group(0))


def _footer(html: str) -> str:
    match = re.search(r'<footer class="site-footer">(.*?)</footer>', html, re.S)
    assert match is not None, "共通フッターがありません"
    return match.group(1)


def _row_names(html: str) -> list[str]:
    return re.findall(r'<span class="comparison-spot-name">([^<]*)</span>', html)


def _scores(html: str) -> list[int]:
    pattern = r'<span class="comparison-score score-\w+">(\d+)</span>'
    return [int(score) for score in re.findall(pattern, html)]


def _formula(html: str) -> tuple[int, int]:
    """詳細の合計式から（基準点, 合計前の点）を取り出す。"""
    match = re.search(r"基準点 (-?\d+) ＋ 項目の点の合計 [+-]?\d+ ＝ (-?\d+)", html)
    assert match is not None, html
    return int(match.group(1)), int(match.group(2))


@pytest.fixture
def default_config_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """設定パスの環境変数を外す（同梱の既定設定を使う）。キャッシュは前後で消す。"""
    monkeypatch.delenv(CONFIG_PATH_ENV, raising=False)
    get_comparison_config.cache_clear()
    yield
    get_comparison_config.cache_clear()


# --- 機能一覧への登録 ------------------------------------------------------------------


def test_default_features_append_comparison_after_spots_and_conditions() -> None:
    from app.main import DEFAULT_FEATURES

    assert DEFAULT_FEATURES == [SPOTS_FEATURE, CONDITIONS_FEATURE, COMPARISON_FEATURE]


# --- 既定の機能一覧での比較画面 --------------------------------------------------------


def test_default_app_shows_compare_nav_and_required_attributions(
    test_settings: Settings, fixed_clock: Any, fake_conditions: Any, default_config_env: None
) -> None:
    """ナビに「比較」があり、フッターに必須出典 3 件が並ぶ（1.5, 10.2）。"""
    with _running(test_settings, fixed_clock, fake_conditions) as (_app, client):
        for path in ("/compare", "/spots"):
            response = client.get(path)
            assert response.status_code == 200
            links = _nav_links(response.text)
            assert ("/compare", "比較") in links
            assert ("/spots", "釣り場") in [(href, label) for href, label in links]

        html = client.get("/compare").text
        footer = _footer(html)
        positions = [footer.find(entry.text) for entry in REQUIRED_ATTRIBUTIONS]
        assert len(REQUIRED_ATTRIBUTIONS) == 3
        assert all(pos >= 0 for pos in positions), footer
        assert positions == sorted(positions)
        # 枠は条件データを要求しない
        assert fake_conditions.call_count == 0


def test_only_spots_marked_in_spots_list_appear_on_comparison_grid(
    test_settings: Settings, fixed_clock: Any, fake_conditions: Any, default_config_env: None
) -> None:
    """釣り場一覧で比較対象にした釣り場だけが、名前順で比較画面に出る（1.1）。"""
    with _running(test_settings, fixed_clock, fake_conditions) as (app, client):
        _register(client, "B港", "35.20", "139.60")
        _register(client, "C浜", "35.30", "139.70")
        _register(client, "A堤防", "35.10", "139.50")

        # まだ比較対象がない: 空状態で、条件データは要求しない
        empty = client.get(GRID_URL)
        assert empty.status_code == 200
        assert _row_names(empty.text) == []
        assert fake_conditions.call_count == 0

        _set_target(client, _id_of(app, "B港"), True)
        _set_target(client, _id_of(app, "A堤防"), True)
        _set_target(client, _id_of(app, "C浜"), True)
        _set_target(client, _id_of(app, "C浜"), False)

        response = client.get(GRID_URL)
        assert response.status_code == 200
        assert _row_names(response.text) == ["A堤防", "B港"]
        assert "C浜" not in response.text
        assert len(_scores(response.text)) > 0
        # 比較対象の 2 釣り場について 1 回ずつ、同じ固定時計の今日〜3 日後で要求する
        assert fake_conditions.call_count == 2
        calls = fake_conditions.calls
        windows = {(c.start_date.isoformat(), c.end_date.isoformat()) for c in calls}
        assert windows == {("2026-12-09", "2026-12-12")}


# --- 設定ファイル（起動時の検証と再起動での反映） ---------------------------------------


def test_invalid_config_fails_startup_and_changed_config_applies_after_restart(
    test_settings: Settings,
    fixed_clock: Any,
    fake_conditions: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    default_config_env: None,
) -> None:
    """不正な設定では起動に失敗し、正しい設定に直して再起動すると変更後の設定で採点する。

    要件 9.4, 9.5。
    """
    config_path = tmp_path / "comparison.toml"
    default_text = DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")
    monkeypatch.setenv(CONFIG_PATH_ENV, str(config_path))

    # 1) 同梱の既定と同じ内容で起動し、釣り場を登録して基準のスコアを得る
    config_path.write_text(default_text, encoding="utf-8")
    with _running(test_settings, fixed_clock, fake_conditions) as (app, client):
        _register(client, "A堤防", "35.10", "139.50")
        spot_id = _id_of(app, "A堤防")
        _set_target(client, spot_id, True)
        before_scores = _scores(client.get(GRID_URL).text)
        before_base, before_raw = _formula(
            client.get(f"/compare/detail?spot_id={spot_id}&date=2026-12-10&hour=7").text
        )
    assert before_base == 50
    assert before_scores

    # 2) 不正な設定（範囲外の値）では起動が設定エラーで失敗し、不正な項目名を示す
    broken_text = default_text.replace("base_points = 50", "base_points = 150", 1)
    assert broken_text != default_text
    config_path.write_text(broken_text, encoding="utf-8")
    get_comparison_config.cache_clear()
    app = _build_default_app(test_settings, fixed_clock, fake_conditions)
    try:
        with pytest.raises(ComparisonConfigError) as excinfo, TestClient(app):
            pass
    finally:
        app.state.engine.dispose()
    assert "scoring.base_points" in str(excinfo.value)

    # 3) 正しい値に直して（基準点を 50 → 30 に変更）再起動すると、変更後の設定で採点する
    changed_text = default_text.replace("base_points = 50", "base_points = 30", 1)
    config_path.write_text(changed_text, encoding="utf-8")
    with _running(test_settings, fixed_clock, fake_conditions) as (_app, client):
        grid = client.get(GRID_URL)
        assert grid.status_code == 200
        assert _row_names(grid.text) == ["A堤防"]  # 同じ DB ファイルの釣り場が残っている
        after_scores = _scores(grid.text)
        after_base, after_raw = _formula(
            client.get(f"/compare/detail?spot_id={spot_id}&date=2026-12-10&hour=7").text
        )
    assert after_base == 30
    assert after_raw == before_raw - 20
    assert len(after_scores) == len(before_scores)
    assert after_scores != before_scores
    assert all(after <= before for after, before in zip(after_scores, before_scores, strict=True))
