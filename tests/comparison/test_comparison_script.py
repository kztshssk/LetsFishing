"""ComparisonScript（app/comparison/static/comparison.js）の静的確認と Node 単体テストの実行。

対象要件: 11.4（3.6 の詳細パネルのエラー表示を含む）
- 枠（page.html）がスクリプトを読み込むこと、配信されること、必要な htmx イベントを登録することを
  HTML とスクリプトの検査で確かめる
- 500 の一覧応答（htmx:responseError）・通信失敗（htmx:sendError）でエラー表示と再読み込みボタンが
  出ること、選択セルの強調、詳細の 404/422/500 の差し込みは Node 単体テスト
  （tests/comparison/comparison.test.js、最小の偽 DOM と偽 htmx）で確かめる
"""

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.spots import service as spot_service

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "app" / "comparison" / "static" / "comparison.js"
NODE_TEST = ROOT / "tests" / "comparison" / "comparison.test.js"
SCRIPT_URL = "/static/comparison/comparison.js"
GRID_URL = "/compare/grid?date=2026-12-10&step=3&range=day"


def _source() -> str:
    assert SCRIPT.is_file(), f"{SCRIPT} がありません"
    return SCRIPT.read_text(encoding="utf-8")


def test_page_loads_the_comparison_script(comparison_client: TestClient) -> None:
    html = comparison_client.get("/compare").text
    assert f'<script src="{SCRIPT_URL}"></script>' in html
    # htmx（base.html）より後に読み込む
    assert html.index("htmx.min.js") < html.index(SCRIPT_URL)


def test_script_is_served_as_javascript(comparison_client: TestClient) -> None:
    response = comparison_client.get(SCRIPT_URL)
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert response.text == _source()


@pytest.mark.parametrize(
    "event_name",
    ["htmx:responseError", "htmx:sendError", "htmx:beforeSwap", "htmx:beforeRequest"],
)
def test_script_registers_htmx_event_listeners(
    comparison_client: TestClient, event_name: str
) -> None:
    src = comparison_client.get(SCRIPT_URL).text
    assert f'"{event_name}"' in src
    assert "addEventListener" in src


def test_script_targets_frame_regions_and_shows_the_failure_message() -> None:
    src = _source()
    for text in (
        '"comparison-grid"',
        '"comparison-detail"',
        "一覧を読み込めませんでした",
        "再読み込み",
        "is-selected",
        "aria-pressed",
    ):
        assert text in src


@pytest.mark.parametrize("forbidden", ["innerHTML", "outerHTML", "insertAdjacentHTML", "eval("])
def test_script_does_not_build_html_from_strings(forbidden: str) -> None:
    """要求の URL などを HTML 文字列として差し込まない（DOM API と textContent だけを使う）。"""
    assert forbidden not in _source()


def test_grid_500_response_is_an_error_for_htmx_and_targets_the_grid(
    comparison_client: TestClient, monkeypatch: pytest.MonkeyPatch, fake_conditions: Any
) -> None:
    """釣り場の読み取り失敗は 500 で返る（htmx は既定で swap せず htmx:responseError を出す）。

    その応答を受ける一覧領域 #comparison-grid が、スクリプトがエラー表示を出す対象である。
    """

    def broken(*args: object, **kwargs: object) -> None:
        raise OperationalError("SELECT spots", {}, Exception("database is locked"))

    monkeypatch.setattr(spot_service, "list_comparison_targets", broken)

    assert comparison_client.get(GRID_URL).status_code == 500
    page = comparison_client.get("/compare").text
    assert 'id="comparison-grid"' in page
    assert fake_conditions.call_count == 0


def test_stylesheet_styles_the_reload_button_and_selected_cell(
    comparison_client: TestClient,
) -> None:
    css = comparison_client.get("/static/comparison/comparison.css").text
    assert ".comparison-reload-button" in css
    assert ".comparison-cell.is-selected" in css


def test_node_unit_tests_pass() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node が PATH にないため JS 単体テストを省略")
    result = subprocess.run(  # noqa: S603
        [node, "--test", str(NODE_TEST)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
