"""条件データ機能のパッケージ骨格とテスト基盤の検証（タスク 1.1、要件 10.4）。

- パッケージとサブパッケージ（domain / parsing / clients / data）が存在すること
- パーサー共通の形式不正エラーと取得失敗エラーが定義されていること
- テスト共通部品（anyio の asyncio バックエンド、固定時計、一時ファイル SQLite、
  HTTP モックルーター、サンプル観測地点 CSV）が使えること
- テストから実ネットワークに出ないこと（未登録の URL への httpx 要求はモックで遮断される）
"""

import csv
import importlib
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import anyio
import httpx
import pytest
import respx
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.time import JST

# --- パッケージ骨格 ---------------------------------------------------------


@pytest.mark.parametrize(
    "module_name",
    [
        "app.conditions",
        "app.conditions.domain",
        "app.conditions.parsing",
        "app.conditions.parsing.errors",
        "app.conditions.clients",
        "app.conditions.clients.errors",
    ],
)
def test_conditions_packages_are_importable(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert module.__name__ == module_name


def test_station_master_data_directory_exists() -> None:
    conditions = importlib.import_module("app.conditions")
    data_dir = Path(conditions.__file__).resolve().parent / "data"
    assert data_dir.is_dir()


# --- エラー型 ---------------------------------------------------------------


def test_source_format_error_carries_message() -> None:
    from app.conditions.parsing.errors import SourceFormatError

    err = SourceFormatError("line 3: shorter than 136 chars")
    assert isinstance(err, Exception)
    assert str(err) == "line 3: shorter than 136 chars"


@pytest.mark.parametrize("kind", ["timeout", "rate_limited", "network"])
def test_source_fetch_error_kinds_without_status(kind: str) -> None:
    from app.conditions.clients.errors import SourceFetchError

    err = SourceFetchError(kind)  # type: ignore[arg-type]
    assert isinstance(err, Exception)
    assert err.kind == kind
    assert err.status_code is None


def test_source_fetch_error_http_status_keeps_status_code() -> None:
    from app.conditions.clients.errors import SourceFetchError

    err = SourceFetchError("http_status", status_code=503)
    assert err.kind == "http_status"
    assert err.status_code == 503
    assert "503" in str(err)


def test_source_fetch_error_rejects_unknown_kind() -> None:
    from app.conditions.clients.errors import SourceFetchError

    with pytest.raises(ValueError):
        SourceFetchError("boom")  # type: ignore[arg-type]


def test_source_fetch_error_kinds_constant_matches_design() -> None:
    from app.conditions.clients.errors import FETCH_ERROR_KINDS

    assert FETCH_ERROR_KINDS == ("timeout", "rate_limited", "http_status", "network")


# --- テスト共通部品 ---------------------------------------------------------


def test_anyio_backend_is_fixed_to_asyncio(anyio_backend: str) -> None:
    assert anyio_backend == "asyncio"


@pytest.mark.anyio
async def test_anyio_marker_runs_coroutine_tests() -> None:
    await anyio.sleep(0)
    assert anyio.get_current_task() is not None


def test_fixed_clock_returns_constant_aware_jst(
    fixed_now: datetime, fixed_clock: Callable[[], datetime]
) -> None:
    assert fixed_now.tzinfo is JST
    assert fixed_clock() == fixed_now
    assert fixed_clock() is fixed_clock()


@pytest.mark.anyio
async def test_conditions_db_is_temp_file_usable_from_worker_thread(
    tmp_path: Path,
    conditions_engine: Engine,
    conditions_session_factory: sessionmaker[Session],
) -> None:
    db_file = Path(conditions_engine.url.database or "")
    assert db_file.is_file()
    assert db_file.resolve().is_relative_to(tmp_path.resolve())

    main_thread = threading.get_ident()

    def query_in_thread() -> tuple[int, int]:
        with conditions_session_factory() as session:
            return session.execute(text("SELECT 1")).scalar_one(), threading.get_ident()

    value, worker_thread = await anyio.to_thread.run_sync(query_in_thread)
    assert value == 1
    assert worker_thread != main_thread


@pytest.mark.anyio
async def test_http_router_serves_registered_routes(http_router: respx.MockRouter) -> None:
    route = http_router.get("https://api.open-meteo.com/v1/forecast").mock(
        return_value=httpx.Response(200, text="{}")
    )
    async with httpx.AsyncClient() as client:
        response = await client.get("https://api.open-meteo.com/v1/forecast")
    assert response.status_code == 200
    assert route.call_count == 1


@pytest.mark.anyio
async def test_unregistered_requests_never_reach_network() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(respx.models.AllMockedAssertionError):
            await client.get(
                "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt/2026/TK.txt"
            )


def test_network_is_blocked_even_without_requesting_router() -> None:
    with httpx.Client() as client, pytest.raises(respx.models.AllMockedAssertionError):
        client.get("https://example.com/")


def test_sample_station_csv_has_expected_columns(sample_stations_csv: Path) -> None:
    with sample_stations_csv.open(encoding="utf-8", newline="") as fp:
        rows = list(csv.DictReader(fp))
    assert rows
    assert list(rows[0].keys()) == ["code", "name", "lat", "lon"]
    codes = [row["code"] for row in rows]
    assert len(codes) == len(set(codes))
    for row in rows:
        assert 20.0 <= float(row["lat"]) <= 46.0
        assert 122.0 <= float(row["lon"]) <= 154.0
