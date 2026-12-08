"""プロジェクト骨格のスモークテスト。

パッケージ構成が import 可能であることを確認する。テストが1件もないと
pytest は終了コード 5 を返すため、骨格の段階でも `uv run pytest` が
正常終了するよう、この確認をテストとして置く。
"""

import importlib

import pytest


@pytest.mark.parametrize("module_name", ["app", "app.core", "app.spots"])
def test_package_is_importable(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert module.__name__ == module_name
