"""比較機能の依存境界と潮位表示の制約の静的検査（タスク 6.1、要件 1.6, 4.4, 4.5）。

- ``app/comparison`` 配下は、上流の公開モジュールだけをインポートする（許可リスト方式）
  - ``app.spots`` は ``service`` / ``models`` だけ（``orm`` / ``router`` / ``schemas`` /
    ``feature`` などは禁止。釣り場の登録・編集・削除の経路に触れない: 1.6）
  - ``app.conditions`` は ``models`` / ``service`` / ``dependencies`` だけ（``clients`` /
    ``cache`` / ``orm`` / ``assembler`` / ``domain`` / ``parsing`` / ``settings`` / ``stations`` /
    ``attribution`` / ``feature`` などは禁止）
  - ``app.spots.service`` と ``app.conditions.dependencies`` をインポートしてよいのは
    ``app.comparison.router`` だけ
  - HTTP クライアント（``httpx`` / ``requests`` / ``urllib.request`` / ``http.client`` /
    ``urllib3`` / ``aiohttp``）はインポートしない（外部 API への直接アクセスをしない）
  - ``app.state.conditions_service`` に直接触れない（``get_conditions_service`` 経由に限る）
- 比較機能のテンプレートと JS に潮位のグラフ要素（svg、canvas）がない（4.4, 4.5）

パッケージ自体の名前（``app.spots`` / ``app.conditions``）は ``from app.conditions import models``
の起点として許可するが、パッケージの再エクスポート経由の名前
（``from app.conditions import MarineConditions`` → ``app.conditions.MarineConditions``）は
公開モジュールを経由しないため違反として扱う。

import の検出は正規表現ではなく AST で行い、相対 import はモジュールの所属パッケージを
基準に絶対名へ解決する。関数内・``TYPE_CHECKING`` 内の import も対象にする。
検出器そのものが違反を見逃さないことも合成ソースで確認する。
（``--import-mode=importlib`` のためテスト同士で import できないので、
``tests/spots/test_boundaries_spots.py`` と同じ最小限の補助関数をここに持つ）
"""

import ast
import re
from pathlib import Path
from typing import Any

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPARISON_DIR = PROJECT_ROOT / "app" / "comparison"
TEMPLATES_DIR = COMPARISON_DIR / "templates"
STATIC_DIR = COMPARISON_DIR / "static"

ROUTER_MODULE = "app.comparison.router"

# 上流パッケージ → 比較側がインポートしてよい公開モジュール（許可リスト）
UPSTREAM_PUBLIC_MODULES: dict[str, tuple[str, ...]] = {
    "app.spots": ("app.spots.service", "app.spots.models"),
    "app.conditions": (
        "app.conditions.models",
        "app.conditions.service",
        "app.conditions.dependencies",
    ),
}

# router だけがインポートしてよい上流モジュール
ROUTER_ONLY_MODULES = ("app.spots.service", "app.conditions.dependencies")

HTTP_CLIENT_MODULES = (
    "httpx",
    "requests",
    "urllib.request",
    "http.client",
    "urllib3",
    "aiohttp",
)

# app.state.conditions_service への直接アクセスを検出するための属性名
FORBIDDEN_ATTRIBUTES = ("conditions_service",)


# --- 静的解析ヘルパー ---


def _module_name(path: Path, root: Path) -> str:
    """``root`` 基準の .py ファイルパスをドット区切りのモジュール名にする。"""
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_relative(module_name: str, is_package: bool, level: int, target: str | None) -> str:
    """相対 import（``level`` 個のドット）を絶対名に解決する。"""
    package_parts = module_name.split(".")
    if not is_package:
        package_parts = package_parts[:-1]
    if level - 1 > len(package_parts):
        raise ValueError(f"relative import beyond top-level package in {module_name}")
    base_parts = package_parts[: len(package_parts) - (level - 1)]
    if target:
        base_parts = [*base_parts, *target.split(".")]
    return ".".join(base_parts)


def imported_modules(source: str, module_name: str, *, is_package: bool = False) -> set[str]:
    """ソース中の import が参照するモジュールの絶対名を集める。

    ``import a.b`` → ``a.b``。``from a.b import c`` → ``a.b`` と ``a.b.c``（``c`` が
    サブモジュールの場合に備える）。相対 import は ``module_name`` 基準で解決する。
    """
    tree = ast.parse(source)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = _resolve_relative(module_name, is_package, node.level, node.module)
            else:
                base = node.module or ""
            if base:
                found.add(base)
            for alias in node.names:
                if alias.name != "*":
                    found.add(f"{base}.{alias.name}" if base else alias.name)
    return found


def _is_within(name: str, package: str) -> bool:
    return name == package or name.startswith(package + ".")


def is_forbidden_for_comparison(name: str, module_name: str) -> bool:
    """``module_name`` のモジュールが ``name`` をインポートすることが禁止かを判定する。"""
    if any(_is_within(name, client) for client in HTTP_CLIENT_MODULES):
        return True
    for package, public_modules in UPSTREAM_PUBLIC_MODULES.items():
        if not _is_within(name, package):
            continue
        if name == package:
            # ``from app.conditions import models`` の起点。中身は別の名前として判定する
            return False
        if not any(_is_within(name, public) for public in public_modules):
            return True
        return module_name != ROUTER_MODULE and any(
            _is_within(name, router_only) for router_only in ROUTER_ONLY_MODULES
        )
    return False


def find_forbidden_imports(source: str, module_name: str, *, is_package: bool = False) -> list[str]:
    """禁止先への import と禁止属性へのアクセスを整列して返す（違反がなければ空）。"""
    violations = {
        name
        for name in imported_modules(source, module_name, is_package=is_package)
        if is_forbidden_for_comparison(name, module_name)
    }
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            violations.add(f"<attribute>.{node.attr}")
    return sorted(violations)


def scan_package(package_dir: Path) -> dict[str, list[str]]:
    """パッケージ配下（サブパッケージを含む）の全 .py を解析し、違反ファイル → 違反先を返す。"""
    violations: dict[str, list[str]] = {}
    for path in sorted(package_dir.rglob("*.py")):
        module_name = _module_name(path, PROJECT_ROOT)
        source = path.read_text(encoding="utf-8")
        found = find_forbidden_imports(source, module_name, is_package=path.name == "__init__.py")
        if found:
            violations[path.relative_to(PROJECT_ROOT).as_posix()] = found
    return violations


# 潮位のグラフ要素: タグとしての <svg> / <canvas>、JS での要素生成
_GRAPH_TAG_RE = re.compile(r"<\s*(svg|canvas)\b", re.IGNORECASE)
_GRAPH_CREATE_RE = re.compile(
    r"createElement(?:NS)?\s*\([^)]*?[\"'](svg|canvas)[\"']", re.IGNORECASE
)


def find_graph_elements(text: str) -> list[str]:
    """テキスト中の svg / canvas 要素（タグと JS での生成）を小文字で返す。"""
    found = [m.group(1).lower() for m in _GRAPH_TAG_RE.finditer(text)]
    found += [m.group(1).lower() for m in _GRAPH_CREATE_RE.finditer(text)]
    return sorted(found)


def scan_graph_elements(files: list[Path]) -> dict[str, list[str]]:
    violations: dict[str, list[str]] = {}
    for path in sorted(files):
        found = find_graph_elements(path.read_text(encoding="utf-8"))
        if found:
            violations[path.relative_to(PROJECT_ROOT).as_posix()] = found
    return violations


# --- 検出器そのものの検証（境界違反を持ち込むとテストが失敗すること） ---


@pytest.mark.parametrize(
    ("source", "module_name", "expected"),
    [
        # 釣り場の非公開モジュール（ORM・ルーター・入力検証・機能登録）
        ("import app.spots.orm\n", "app.comparison.router", ["app.spots.orm"]),
        (
            "from app.spots.orm import SpotRecord\n",
            "app.comparison.grid_builder",
            ["app.spots.orm", "app.spots.orm.SpotRecord"],
        ),
        ("from app.spots import router\n", "app.comparison.router", ["app.spots.router"]),
        (
            "from app.spots.schemas import SpotForm\n",
            "app.comparison.query",
            ["app.spots.schemas", "app.spots.schemas.SpotForm"],
        ),
        ("from app.spots import feature\n", "app.comparison.feature", ["app.spots.feature"]),
        # 条件データの非公開モジュール
        (
            "from app.conditions import clients\n",
            "app.comparison.fetcher",
            ["app.conditions.clients"],
        ),
        (
            "from app.conditions.clients.open_meteo import OpenMeteoClient\n",
            "app.comparison.fetcher",
            [
                "app.conditions.clients.open_meteo",
                "app.conditions.clients.open_meteo.OpenMeteoClient",
            ],
        ),
        ("import app.conditions.cache\n", "app.comparison.fetcher", ["app.conditions.cache"]),
        ("import app.conditions.orm as t\n", "app.comparison.router", ["app.conditions.orm"]),
        (
            "from app.conditions.assembler import assemble\n",
            "app.comparison.grid_builder",
            ["app.conditions.assembler", "app.conditions.assembler.assemble"],
        ),
        (
            "from app.conditions.domain.tide_phase import tide_phase\n",
            "app.comparison.tide_view",
            ["app.conditions.domain.tide_phase", "app.conditions.domain.tide_phase.tide_phase"],
        ),
        (
            "from app.conditions import parsing\n",
            "app.comparison.router",
            ["app.conditions.parsing"],
        ),
        (
            "from app.conditions import settings\n",
            "app.comparison.config",
            ["app.conditions.settings"],
        ),
        (
            "from app.conditions.attribution import get_attributions\n",
            "app.comparison.view_models",
            ["app.conditions.attribution", "app.conditions.attribution.get_attributions"],
        ),
        # パッケージの再エクスポート経由も公開モジュールを経由しないので違反
        (
            "from app.conditions import MarineConditions\n",
            "app.comparison.fetcher",
            ["app.conditions.MarineConditions"],
        ),
        # router 以外からの app.spots.service / app.conditions.dependencies
        (
            "from app.spots import service\n",
            "app.comparison.grid_builder",
            ["app.spots.service"],
        ),
        (
            "from app.conditions.dependencies import get_conditions_service\n",
            "app.comparison.fetcher",
            [
                "app.conditions.dependencies",
                "app.conditions.dependencies.get_conditions_service",
            ],
        ),
        # HTTP クライアント
        ("import httpx\n", "app.comparison.fetcher", ["httpx"]),
        (
            "from httpx import AsyncClient\n",
            "app.comparison.fetcher",
            ["httpx", "httpx.AsyncClient"],
        ),
        ("import requests\n", "app.comparison.fetcher", ["requests"]),
        ("from urllib import request\n", "app.comparison.fetcher", ["urllib.request"]),
        ("import urllib.request\n", "app.comparison.fetcher", ["urllib.request"]),
        ("import http.client\n", "app.comparison.fetcher", ["http.client"]),
        ("import aiohttp\n", "app.comparison.fetcher", ["aiohttp"]),
        # app/comparison/router.py から見て「..」は app パッケージ
        (
            "from ..conditions import cache\n",
            "app.comparison.router",
            ["app.conditions.cache"],
        ),
        (
            "from ..spots.orm import SpotRecord\n",
            "app.comparison.router",
            [
                "app.spots.orm",
                "app.spots.orm.SpotRecord",
            ],
        ),
        # 関数内・TYPE_CHECKING 内の import も検出する
        ("def f():\n    import httpx\n", "app.comparison.fetcher", ["httpx"]),
        (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from app.conditions.cache import ConditionsCache\n",
            "app.comparison.fetcher",
            ["app.conditions.cache", "app.conditions.cache.ConditionsCache"],
        ),
        # app.state.conditions_service への直接アクセス
        (
            "def f(request):\n    return request.app.state.conditions_service\n",
            "app.comparison.router",
            ["<attribute>.conditions_service"],
        ),
    ],
)
def test_comparison_checker_detects_violations(
    source: str, module_name: str, expected: list[str]
) -> None:
    assert find_forbidden_imports(source, module_name) == expected


@pytest.mark.parametrize(
    ("source", "module_name"),
    [
        ("from app.spots.models import SpotDTO, SpotType\n", "app.comparison.grid_builder"),
        ("from app.spots import service as spot_service\n", "app.comparison.router"),
        ("from app.spots.service import list_comparison_targets\n", "app.comparison.router"),
        ("from app.conditions.models import MarineConditions\n", "app.comparison.fetcher"),
        ("from app.conditions import models\n", "app.comparison.labels"),
        ("from app.conditions.service import ConditionsService\n", "app.comparison.fetcher"),
        (
            "from app.conditions.dependencies import get_conditions_service\n",
            "app.comparison.router",
        ),
        ("from app.core.time import JST\n", "app.comparison.query"),
        ("from urllib.parse import urlencode\n", "app.comparison.query"),
        ("import anyio.to_thread\n", "app.comparison.router"),
        ("from sqlalchemy.orm import Session\n", "app.comparison.router"),
        ("from . import scoring\n", "app.comparison.grid_builder"),
        ("from .config import ComparisonConfig\n", "app.comparison.router"),
        ("import httpxx\n", "app.comparison.fetcher"),  # 接頭辞が一致するだけの別パッケージ
        ("from app.spotsx import y\n", "app.comparison.router"),
        ("from app.conditionsx.clients import y\n", "app.comparison.router"),
    ],
)
def test_comparison_checker_allows_permitted_imports(source: str, module_name: str) -> None:
    assert find_forbidden_imports(source, module_name) == []


def test_relative_import_in_package_init_resolves_against_the_package_itself() -> None:
    # app/comparison/__init__.py の「.」は app.comparison、「..」は app
    assert find_forbidden_imports(
        "from ..conditions import clients\n", "app.comparison", is_package=True
    ) == ["app.conditions.clients"]
    assert (
        find_forbidden_imports("from .config import X\n", "app.comparison", is_package=True) == []
    )


def test_scan_package_reports_violating_files(tmp_path: Path, monkeypatch: Any) -> None:
    """実ファイルとして禁止モジュールを試しにインポートすると、走査結果に違反として現れる。"""
    pkg = tmp_path / "app" / "comparison"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "ok.py").write_text("from app.conditions.models import TidePhase\n", encoding="utf-8")
    (pkg / "bad.py").write_text(
        "import httpx\nfrom app.conditions import clients\n", encoding="utf-8"
    )
    (pkg / "worse.py").write_text("from ..spots.orm import SpotRecord\n", encoding="utf-8")
    monkeypatch.setattr(f"{__name__}.PROJECT_ROOT", tmp_path)

    assert scan_package(pkg) == {
        "app/comparison/bad.py": ["app.conditions.clients", "httpx"],
        "app/comparison/worse.py": ["app.spots.orm", "app.spots.orm.SpotRecord"],
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('<svg viewBox="0 0 10 10"><path d="M0 0"/></svg>', ["svg"]),
        ("<div><canvas id='tide-chart'></canvas></div>", ["canvas"]),
        ("<SVG></SVG>", ["svg"]),
        ("< canvas>", ["canvas"]),
        ('var c = document.createElement("canvas");', ["canvas"]),
        ('doc.createElementNS("http://www.w3.org/2000/svg", "svg")', ["svg"]),
    ],
)
def test_graph_element_checker_detects_svg_and_canvas(text: str, expected: list[str]) -> None:
    assert find_graph_elements(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        '<table class="comparison-table"><td class="comparison-cell"></td></table>',
        '<span class="svg-icon">潮位</span>',  # クラス名の一部は要素ではない
        'var box = doc.createElement("div");',
        "<!-- 潮位のグラフ（canvas）は描かない -->",
    ],
)
def test_graph_element_checker_ignores_non_graph_markup(text: str) -> None:
    assert find_graph_elements(text) == []


def test_scan_graph_elements_reports_a_violating_template(tmp_path: Path, monkeypatch: Any) -> None:
    tpl = tmp_path / "app" / "comparison" / "templates" / "comparison" / "partials"
    tpl.mkdir(parents=True)
    (tpl / "ok.html").write_text("<table></table>", encoding="utf-8")
    (tpl / "chart.html").write_text("<svg><polyline/></svg>", encoding="utf-8")
    monkeypatch.setattr(f"{__name__}.PROJECT_ROOT", tmp_path)

    assert scan_graph_elements(list(tpl.rglob("*.html"))) == {
        "app/comparison/templates/comparison/partials/chart.html": ["svg"]
    }


# --- 実際のソースツリーの検証 ---


def test_comparison_package_imports_only_public_upstream_modules() -> None:
    files = list(COMPARISON_DIR.rglob("*.py"))
    assert files, "app/comparison 配下に .py が見つからない"
    # router が実際に上流の公開入口を使っていること（走査対象に含まれていることの確認）
    router_imports = imported_modules(
        (COMPARISON_DIR / "router.py").read_text(encoding="utf-8"), ROUTER_MODULE
    )
    assert "app.spots.service" in router_imports
    assert "app.conditions.dependencies" in router_imports
    assert scan_package(COMPARISON_DIR) == {}


def test_comparison_templates_and_scripts_have_no_tide_graph_elements() -> None:
    templates = list(TEMPLATES_DIR.rglob("*.html"))
    assert templates, "app/comparison/templates 配下に .html が見つからない"
    scripts = list(STATIC_DIR.rglob("*.js"))
    assert scripts, "app/comparison/static 配下に .js が見つからない"
    assert scan_graph_elements([*templates, *scripts]) == {}
