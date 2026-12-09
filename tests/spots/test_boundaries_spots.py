"""依存方向と公開境界のテスト（7.1, 7.6, 7.7, 8.10）。

- ``app.spots`` は ``app.conditions`` / ``app.comparison`` を import しない
- ``app.core`` は機能パッケージ（``app.core`` 以外の ``app.*``）を import しない
  （composition root の ``app/main.py`` は ``app/core`` の外にあるため対象外）
- 公開読み取り関数は ``SpotDTO`` だけを返し、``SpotRecord`` を返さない

import の検出は正規表現ではなく AST で行い、相対 import はモジュールの所属パッケージを
基準に絶対名へ解決する。検出器そのものが違反を見逃さないことも合成ソースで確認する。
"""

import ast
import typing
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

import pytest
from sqlalchemy.orm import Session

from app.core.time import JST
from app.spots.models import SpotDTO, SpotType
from app.spots.orm import SpotRecord
from app.spots.service import get_spot, list_comparison_targets, list_spots

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = PROJECT_ROOT / "app"
SPOTS_DIR = APP_DIR / "spots"
CORE_DIR = APP_DIR / "core"

SPOTS_FORBIDDEN = ("app.conditions", "app.comparison")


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
    関数内・``TYPE_CHECKING`` 内の import も含めて全ノードを走査する。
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


def find_forbidden_imports(
    source: str,
    module_name: str,
    is_forbidden: Callable[[str], bool],
    *,
    is_package: bool = False,
) -> list[str]:
    """``is_forbidden`` に該当する import 先を整列して返す（違反がなければ空）。"""
    return sorted(
        name
        for name in imported_modules(source, module_name, is_package=is_package)
        if is_forbidden(name)
    )


def forbidden_for_spots(name: str) -> bool:
    return any(_is_within(name, pkg) for pkg in SPOTS_FORBIDDEN)


def forbidden_for_core(name: str) -> bool:
    """``app.core`` 以外の ``app.*``（機能パッケージ・``app.main`` など）を禁止する。"""
    return name.startswith("app.") and not _is_within(name, "app.core")


def scan_package(package_dir: Path, is_forbidden: Callable[[str], bool]) -> dict[str, list[str]]:
    """パッケージ配下の全 .py を解析し、違反のあるファイル → 違反先の対応を返す。"""
    violations: dict[str, list[str]] = {}
    for path in sorted(package_dir.rglob("*.py")):
        module_name = _module_name(path, PROJECT_ROOT)
        source = path.read_text(encoding="utf-8")
        found = find_forbidden_imports(
            source, module_name, is_forbidden, is_package=path.name == "__init__.py"
        )
        if found:
            violations[path.relative_to(PROJECT_ROOT).as_posix()] = found
    return violations


# --- 検出器そのものの検証（境界違反を持ち込むとテストが失敗すること） ---


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from app.conditions import service\n", ["app.conditions", "app.conditions.service"]),
        (
            "from app.conditions.models import MarineConditions\n",
            ["app.conditions.models", "app.conditions.models.MarineConditions"],
        ),
        ("import app.comparison.scoring\n", ["app.comparison.scoring"]),
        ("import app.comparison as cmp\n", ["app.comparison"]),
        ("from app import conditions\n", ["app.conditions"]),
        # app/spots/router.py から見て「..」は app パッケージ
        ("from ..conditions import service\n", ["app.conditions", "app.conditions.service"]),
        ("from .. import comparison\n", ["app.comparison"]),
        # 関数内・TYPE_CHECKING 内の import も検出する
        ("def f():\n    import app.conditions\n", ["app.conditions"]),
        (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from app.comparison.router import router\n",
            ["app.comparison.router", "app.comparison.router.router"],
        ),
    ],
)
def test_spots_checker_detects_violations(source: str, expected: list[str]) -> None:
    assert find_forbidden_imports(source, "app.spots.router", forbidden_for_spots) == expected


@pytest.mark.parametrize(
    "source",
    [
        "from app.core.db import Base\n",
        "from app.spots.models import SpotDTO\n",
        "from . import service\n",
        "from .models import SpotType\n",
        "import app.spots.orm  # noqa: F401\n",
        "import conditions\n",  # app 配下ではない同名モジュールは対象外
        "from app.conditionsx import y\n",  # 接頭辞が一致するだけの別パッケージは対象外
    ],
)
def test_spots_checker_allows_permitted_imports(source: str) -> None:
    assert find_forbidden_imports(source, "app.spots.router", forbidden_for_spots) == []


def test_relative_import_in_package_init_resolves_against_the_package_itself() -> None:
    # app/spots/__init__.py の「.」は app.spots、「..」は app
    assert find_forbidden_imports(
        "from ..conditions import x\n", "app.spots", forbidden_for_spots, is_package=True
    ) == ["app.conditions", "app.conditions.x"]
    assert (
        find_forbidden_imports(
            "from .router import router\n", "app.spots", forbidden_for_spots, is_package=True
        )
        == []
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "from app.spots.models import SpotDTO\n",
            ["app.spots.models", "app.spots.models.SpotDTO"],
        ),
        ("import app.conditions\n", ["app.conditions"]),
        ("from app.comparison import feature\n", ["app.comparison", "app.comparison.feature"]),
        ("from app import spots\n", ["app.spots"]),
        ("from app.main import app\n", ["app.main", "app.main.app"]),
        # app/core/db.py から見て「..spots」は app.spots
        ("from ..spots import service\n", ["app.spots", "app.spots.service"]),
    ],
)
def test_core_checker_detects_violations(source: str, expected: list[str]) -> None:
    assert find_forbidden_imports(source, "app.core.db", forbidden_for_core) == expected


@pytest.mark.parametrize(
    "source",
    [
        "from app.core.config import Settings\n",
        "from app.core import time as core_time\n",
        "from .time import JST\n",
        "from . import geo\n",
        "import sqlalchemy\n",
    ],
)
def test_core_checker_allows_core_and_third_party(source: str) -> None:
    assert find_forbidden_imports(source, "app.core.db", forbidden_for_core) == []


def test_scan_package_reports_a_violating_file(tmp_path: Path, monkeypatch: Any) -> None:
    """実ファイルとして違反を持ち込むと、走査結果に違反として現れる。"""
    pkg = tmp_path / "app" / "spots"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "ok.py").write_text("from app.core.db import Base\n", encoding="utf-8")
    (pkg / "bad.py").write_text("from ..comparison import scoring\n", encoding="utf-8")
    monkeypatch.setattr(f"{__name__}.PROJECT_ROOT", tmp_path)

    assert scan_package(pkg, forbidden_for_spots) == {
        "app/spots/bad.py": ["app.comparison", "app.comparison.scoring"]
    }


# --- 実際のソースツリーの検証 ---


def test_spots_package_does_not_import_conditions_or_comparison() -> None:
    assert list(SPOTS_DIR.rglob("*.py")), "app/spots 配下に .py が見つからない"
    assert scan_package(SPOTS_DIR, forbidden_for_spots) == {}


def test_core_package_does_not_import_feature_packages() -> None:
    # app/main.py（composition root）は app/core の外にあり走査対象外
    core_files = list(CORE_DIR.rglob("*.py"))
    assert core_files, "app/core 配下に .py が見つからない"
    assert APP_DIR / "main.py" not in core_files
    assert scan_package(CORE_DIR, forbidden_for_core) == {}


# --- 公開読み取り関数が DTO だけを返すこと ---

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)


def _insert(session: Session, name: str, *, is_comparison_target: bool) -> SpotRecord:
    record = SpotRecord(
        name=name,
        lat=35.13,
        lon=139.61,
        spot_type=SpotType.ROCKY,
        sea_bearing_deg=90,
        memo="メモ",
        is_comparison_target=is_comparison_target,
        tide_station_override="TK",
        created_at=NOW,
        updated_at=NOW,
    )
    session.add(record)
    session.commit()
    return record


def _annotation_types(annotation: Any) -> set[Any]:
    """``list[SpotDTO]`` や ``SpotDTO | None`` を構成する型を再帰的に集める。"""
    args = get_args(annotation)
    if not args:
        return {annotation}
    types: set[Any] = set()
    for arg in args:
        types |= _annotation_types(arg)
    return types


@pytest.mark.parametrize("func", [list_spots, list_comparison_targets, get_spot])
def test_public_read_functions_are_annotated_to_return_spot_dto(func: Callable[..., Any]) -> None:
    returned = typing.get_type_hints(func)["return"]
    types = _annotation_types(returned)
    assert SpotDTO in types
    assert SpotRecord not in types
    assert types <= {SpotDTO, type(None)}


def test_public_read_functions_return_only_spot_dto_instances(db_session: Session) -> None:
    target = _insert(db_session, "城ヶ島堤防", is_comparison_target=True)
    _insert(db_session, "剱崎磯", is_comparison_target=False)

    spots = list_spots(db_session)
    targets = list_comparison_targets(db_session)
    one = get_spot(db_session, target.id)

    assert len(spots) == 2
    assert len(targets) == 1
    for value in [*spots, *targets, one]:
        assert type(value) is SpotDTO
        assert not isinstance(value, SpotRecord)
    assert isinstance(spots, list)
    assert isinstance(targets, list)


def test_get_spot_for_missing_id_returns_none_not_a_record(db_session: Session) -> None:
    _insert(db_session, "城ヶ島堤防", is_comparison_target=True)

    assert get_spot(db_session, 999_999) is None
