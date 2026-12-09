"""SpotMapScript（app/spots/static/spot_map.js）の静的確認と Node 単体テストの実行。

対象要件: 1.1, 1.2, 2.9, 3.3, 3.4, 3.5, 4.2, 4.3, 8.3, 8.4
ブラウザでの地図操作の確認は 6.2 の E2E で行う。
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "app" / "spots" / "static" / "spot_map.js"
NODE_TEST = ROOT / "tests" / "spots" / "spot_map.test.js"


def _source() -> str:
    assert SCRIPT.is_file(), f"{SCRIPT} がありません"
    return SCRIPT.read_text(encoding="utf-8")


def test_script_uses_osm_standard_tiles_with_attribution() -> None:
    src = _source()
    assert "https://tile.openstreetmap.org/{z}/{x}/{y}.png" in src
    assert "© OpenStreetMap contributors" in src
    assert "https://www.openstreetmap.org/copyright" in src


def test_script_exposes_public_api() -> None:
    src = _source()
    for name in (
        "createBaseMap",
        "initSpotFormMap",
        "initSpotListMap",
        "computeBearingDeg",
        "SpotMap",
    ):
        assert name in src


@pytest.mark.parametrize(
    "forbidden",
    [
        "offline",
        "prefetch",
        "serviceWorker",
        "caches.open",
        "indexedDB",
        "localStorage",
        "saveTiles",
    ],
)
def test_script_has_no_tile_prefetch_or_offline_storage(forbidden: str) -> None:
    assert forbidden.lower() not in _source().lower()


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
