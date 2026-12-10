"""結果形式（``MarineConditions``）の契約テスト（10.1, 10.2）。

``MarineConditions.model_json_schema()`` を ``SCHEMA_VERSION`` ごとのスナップショット
（``fixtures/marine_conditions_schema_v{SCHEMA_VERSION}.json``）と比較する。

- ``SCHEMA_VERSION`` を変えずに DTO のフィールド名・型・列挙値などを変えると、
  スナップショットと一致せずテストが失敗する
- ``SCHEMA_VERSION`` を上げると、その版のスナップショットがないためテストが失敗する

形式を意図して変えるときの手順:

1. ``app/conditions/models.py`` の ``SCHEMA_VERSION`` を上げる（フィールド追加はマイナー版、
   削除・意味変更はメジャー版）
2. ``UPDATE_SCHEMA_SNAPSHOT=1 uv run pytest tests/conditions/test_contract.py`` を実行して
   新しい版のスナップショットを作る（既存の版のスナップショットは上書きしない。
   同じ版のまま作り直す必要があるときは、そのファイルを手で削除してから実行する）
3. 作られたスナップショットを確認してコミットし、spot-comparison を再確認する
"""

import copy
import difflib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from app.conditions.models import SCHEMA_VERSION, MarineConditions

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
UPDATE_ENV = "UPDATE_SCHEMA_SNAPSHOT"


def snapshot_path(version: str) -> Path:
    return FIXTURES_DIR / f"marine_conditions_schema_v{version}.json"


def current_snapshot() -> dict[str, Any]:
    """現在の版とスキーマをまとめたスナップショットの内容。"""
    return {"schema_version": SCHEMA_VERSION, "schema": MarineConditions.model_json_schema()}


def render(snapshot: dict[str, Any]) -> str:
    """キー順・インデントを固定した決定的な JSON 文字列にする。"""
    return json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _update_requested() -> bool:
    return os.environ.get(UPDATE_ENV, "") not in ("", "0")


def test_schema_rendering_is_deterministic() -> None:
    assert render(current_snapshot()) == render(current_snapshot())


def test_schema_version_has_major_minor_format() -> None:
    major, _, minor = SCHEMA_VERSION.partition(".")
    assert major.isdigit() and minor.isdigit(), SCHEMA_VERSION


def test_marine_conditions_schema_matches_snapshot_for_current_version() -> None:
    path = snapshot_path(SCHEMA_VERSION)
    actual = render(current_snapshot())

    if not path.exists():
        if _update_requested():
            path.write_text(actual, encoding="utf-8", newline="\n")
            pytest.skip(f"{path.name} を作成した。内容を確認してコミットすること")
        pytest.fail(
            f"SCHEMA_VERSION={SCHEMA_VERSION!r} のスナップショット {path.name} がない。"
            f"形式を変えて版を上げた場合は {UPDATE_ENV}=1 を付けて pytest を実行し、"
            "新しいスナップショットを作ってコミットすること"
        )

    expected_text = path.read_text(encoding="utf-8")
    expected = json.loads(expected_text)
    assert expected.get("schema_version") == SCHEMA_VERSION, (
        f"{path.name} の schema_version が {SCHEMA_VERSION!r} と一致しない"
    )

    if json.loads(actual) != expected:
        diff = "".join(
            difflib.unified_diff(
                render(expected).splitlines(keepends=True),
                actual.splitlines(keepends=True),
                fromfile=f"snapshot ({path.name})",
                tofile="current MarineConditions.model_json_schema()",
            )
        )
        pytest.fail(
            "MarineConditions の JSON スキーマが SCHEMA_VERSION="
            f"{SCHEMA_VERSION!r} のスナップショットと一致しない。\n"
            "形式を意図して変えた場合は app/conditions/models.py の SCHEMA_VERSION を上げ"
            "（追加はマイナー版、削除・意味変更はメジャー版）、"
            f"{UPDATE_ENV}=1 を付けて pytest を実行して新しいスナップショットを作り、"
            "spot-comparison を再確認すること。\n"
            f"{diff}"
        )


def test_snapshot_detects_a_renamed_field() -> None:
    """フィールド名を変えたスキーマはスナップショットと一致しない（検出器の自己検証）。"""
    path = snapshot_path(SCHEMA_VERSION)
    if not path.exists():
        pytest.skip("現在の版のスナップショットがない（上のテストが失敗として報告する）")
    expected = json.loads(path.read_text(encoding="utf-8"))

    tampered = copy.deepcopy(expected)
    properties = tampered["schema"]["properties"]
    properties["generated_at_jst"] = properties.pop("generated_at")
    tampered["schema"]["required"] = [
        "generated_at_jst" if name == "generated_at" else name
        for name in tampered["schema"]["required"]
    ]

    assert json.loads(render(tampered)) != expected
