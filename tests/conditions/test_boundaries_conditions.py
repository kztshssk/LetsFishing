"""条件データパッケージの依存境界のテスト（1.7）。

``app.conditions`` は座標・期間・地点コードを引数で受け取るだけで、釣り場（``app.spots``）・
比較（``app.comparison``）のパッケージを import しない。

import の検出は正規表現ではなく AST で行い、相対 import はモジュールの所属パッケージを
基準に絶対名へ解決する。関数内・``TYPE_CHECKING`` 内の import も対象にする。
検出器そのものが違反を見逃さないことも合成ソースで確認する。
（``--import-mode=importlib`` のためテスト同士で import できないので、
``tests/spots/test_boundaries_spots.py`` と同じ最小限の補助関数をここに持つ）
"""

import ast
from pathlib import Path
from typing import Any

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONDITIONS_DIR = PROJECT_ROOT / "app" / "conditions"

CONDITIONS_FORBIDDEN = ("app.spots", "app.comparison")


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


def forbidden_for_conditions(name: str) -> bool:
    return any(name == pkg or name.startswith(pkg + ".") for pkg in CONDITIONS_FORBIDDEN)


def find_forbidden_imports(source: str, module_name: str, *, is_package: bool = False) -> list[str]:
    """禁止先への import を整列して返す（違反がなければ空）。"""
    return sorted(
        name
        for name in imported_modules(source, module_name, is_package=is_package)
        if forbidden_for_conditions(name)
    )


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


# --- 検出器そのものの検証（境界違反を持ち込むとテストが失敗すること） ---


@pytest.mark.parametrize(
    ("source", "module_name", "expected"),
    [
        ("import app.spots\n", "app.conditions.service", ["app.spots"]),
        ("import app.spots.service as s\n", "app.conditions.service", ["app.spots.service"]),
        ("import app.comparison.scoring\n", "app.conditions.service", ["app.comparison.scoring"]),
        (
            "from app.spots.models import SpotDTO\n",
            "app.conditions.service",
            ["app.spots.models", "app.spots.models.SpotDTO"],
        ),
        (
            "from app.comparison import feature\n",
            "app.conditions.service",
            ["app.comparison", "app.comparison.feature"],
        ),
        ("from app import spots\n", "app.conditions.service", ["app.spots"]),
        ("from app import comparison, core\n", "app.conditions.service", ["app.comparison"]),
        # app/conditions/service.py から見て「..」は app パッケージ
        (
            "from ..spots import service\n",
            "app.conditions.service",
            ["app.spots", "app.spots.service"],
        ),
        ("from .. import comparison\n", "app.conditions.service", ["app.comparison"]),
        # サブパッケージ（app/conditions/domain/tide.py）から見て「...」は app パッケージ
        (
            "from ...spots.models import SpotDTO\n",
            "app.conditions.domain.tide",
            ["app.spots.models", "app.spots.models.SpotDTO"],
        ),
        # 関数内・TYPE_CHECKING 内の import も検出する
        ("def f():\n    import app.spots\n", "app.conditions.service", ["app.spots"]),
        (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from app.comparison.router import router\n",
            "app.conditions.service",
            ["app.comparison.router", "app.comparison.router.router"],
        ),
    ],
)
def test_conditions_checker_detects_violations(
    source: str, module_name: str, expected: list[str]
) -> None:
    assert find_forbidden_imports(source, module_name) == expected


@pytest.mark.parametrize(
    "source",
    [
        "from app.core.time import JST\n",
        "from app.conditions.models import MarineConditions\n",
        "from . import models\n",
        "from .domain.geo import round_coord\n",
        "import httpx\n",
        "import spots\n",  # app 配下ではない同名モジュールは対象外
        "from app.spotsx import y\n",  # 接頭辞が一致するだけの別パッケージは対象外
        "from app.comparisons import y\n",
    ],
)
def test_conditions_checker_allows_permitted_imports(source: str) -> None:
    assert find_forbidden_imports(source, "app.conditions.service") == []


def test_relative_import_in_package_init_resolves_against_the_package_itself() -> None:
    # app/conditions/__init__.py の「.」は app.conditions、「..」は app
    assert find_forbidden_imports("from ..spots import x\n", "app.conditions", is_package=True) == [
        "app.spots",
        "app.spots.x",
    ]
    assert (
        find_forbidden_imports("from .models import X\n", "app.conditions", is_package=True) == []
    )


def test_scan_package_reports_violations_in_subpackages(tmp_path: Path, monkeypatch: Any) -> None:
    """実ファイルとして違反を持ち込むと（サブパッケージ内でも）走査結果に現れる。"""
    pkg = tmp_path / "app" / "conditions"
    sub = pkg / "domain"
    sub.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "ok.py").write_text("from app.core.time import JST\n", encoding="utf-8")
    (pkg / "bad.py").write_text("from app import spots\n", encoding="utf-8")
    (sub / "__init__.py").write_text("", encoding="utf-8")
    (sub / "worse.py").write_text("from ...comparison import scoring\n", encoding="utf-8")
    monkeypatch.setattr(f"{__name__}.PROJECT_ROOT", tmp_path)

    assert scan_package(pkg) == {
        "app/conditions/bad.py": ["app.spots"],
        "app/conditions/domain/worse.py": ["app.comparison", "app.comparison.scoring"],
    }


# --- 実際のソースツリーの検証 ---


def test_conditions_package_does_not_import_spots_or_comparison() -> None:
    files = list(CONDITIONS_DIR.rglob("*.py"))
    assert files, "app/conditions 配下に .py が見つからない"
    # サブパッケージ（domain / parsing / clients）も走査対象に含まれていること
    assert any(len(p.relative_to(CONDITIONS_DIR).parts) > 1 for p in files)
    assert scan_package(CONDITIONS_DIR) == {}
