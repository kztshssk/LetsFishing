"""納品物の書き出し（scripts/export_delivery.py）のテスト。リポジトリの HEAD を実際に書き出す。"""

import zipfile
from pathlib import Path

import pytest

from scripts import export_delivery


def test_export_contains_only_allowlisted_paths(tmp_path: Path) -> None:
    output = export_delivery.export("HEAD", tmp_path / "delivery.zip")

    with zipfile.ZipFile(output) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
    tops = {name.removeprefix("letsfishing/").split("/")[0] for name in names}
    assert tops == {"app", "tests", "pyproject.toml", "uv.lock", ".kiro"}
    kiro_children = {
        "/".join(name.removeprefix("letsfishing/").split("/")[:2])
        for name in names
        if name.startswith("letsfishing/.kiro/")
    }
    assert kiro_children == {".kiro/specs", ".kiro/steering"}


def test_internal_paths_are_reported_as_excluded() -> None:
    excluded = export_delivery.excluded_top_level(export_delivery.resolve_commit("HEAD"))

    assert {".claude", "CLAUDE.md"} <= set(excluded)


@pytest.mark.parametrize(
    "name",
    [
        "letsfishing/CLAUDE.md",
        "letsfishing/.claude/settings.json",
        "letsfishing/app/.claude/skills/x/SKILL.md",
        "letsfishing/.kiro/settings/templates/specs/design.md",
    ],
)
def test_forbidden_paths_are_detected(name: str) -> None:
    assert export_delivery.forbidden_entries([name]) == [name]


@pytest.mark.parametrize(
    "name",
    ["letsfishing/app/main.py", "letsfishing/.kiro/specs/spot-registry/design.md"],
)
def test_deliverable_paths_are_not_flagged(name: str) -> None:
    assert export_delivery.forbidden_entries([name]) == []
