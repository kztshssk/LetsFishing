"""条件データ機能の結線（5.1: CONDITIONS_FEATURE、起動・終了フック、FastAPI 依存）のテスト。

- 機能モジュール ``CONDITIONS_FEATURE`` は画面・ルーターを持たず、起動フックでサービスを組み立て、
  終了フックで httpx クライアントを閉じる（要件 10.4）
- ``feature`` のインポートでキャッシュテーブル 2 つが ``Base`` に登録され、アプリ起動時に
  SQLite に作成される（要件 7.7）
- 起動後は ``get_conditions_service`` で ``app.state.conditions_service`` が得られ、
  ``dependency_overrides`` で HTTP モックのサービスに差し替えられる（要件 10.4）
- パッケージは公開物（DTO、サービス、出典一覧、入力エラー）を再エクスポートする（要件 9.4）
- 既定構成（``app.main.DEFAULT_FEATURES``）では spots の後ろに conditions が並ぶ

起動フックはネットワークに出ない（オブジェクトの組み立てとローカルの地点マスタ読み込みだけ）。
respx の autouse ルーターが未登録の要求を遮断するため、出れば失敗する。
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

import anyio
import httpx
import pydantic
import pytest
import respx
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.db import Base

CACHE_TABLES = ("conditions_forecast_cache", "conditions_tide_table_cache")


def _hook_app(session_factory: sessionmaker[Session]) -> FastAPI:
    """起動フックだけを試すためのテスト用アプリ（``app.state.session_factory`` のみ設定）。"""
    app = FastAPI()
    app.state.session_factory = session_factory
    return app


# --- 機能モジュールの定義 ---------------------------------------------------------------


def test_conditions_feature_has_hooks_and_no_screens() -> None:
    from app.conditions.feature import (
        CONDITIONS_FEATURE,
        close_conditions_service,
        init_conditions_service,
    )
    from app.core.features import FeatureModule

    assert isinstance(CONDITIONS_FEATURE, FeatureModule)
    assert CONDITIONS_FEATURE.name == "conditions"
    assert CONDITIONS_FEATURE.startup_hooks == (init_conditions_service,)
    assert CONDITIONS_FEATURE.shutdown_hooks == (close_conditions_service,)
    assert CONDITIONS_FEATURE.routers == ()
    assert CONDITIONS_FEATURE.static_mounts == ()
    assert CONDITIONS_FEATURE.nav_items == ()
    assert CONDITIONS_FEATURE.attributions == ()


def test_feature_import_registers_cache_tables() -> None:
    import app.conditions.feature  # noqa: F401  （インポートでテーブルが登録されること）

    for table in CACHE_TABLES:
        assert table in Base.metadata.tables


def test_default_features_place_conditions_after_spots() -> None:
    from app.conditions.feature import CONDITIONS_FEATURE
    from app.main import DEFAULT_FEATURES
    from app.spots.feature import SPOTS_FEATURE

    assert DEFAULT_FEATURES[0] is SPOTS_FEATURE
    assert DEFAULT_FEATURES[1] is CONDITIONS_FEATURE


# --- 起動・終了フック ------------------------------------------------------------------


@pytest.mark.anyio
async def test_startup_hook_builds_service_and_shutdown_closes_client(
    conditions_session_factory: sessionmaker[Session], http_router: respx.MockRouter
) -> None:
    from app.conditions.feature import close_conditions_service, init_conditions_service
    from app.conditions.service import ConditionsService
    from app.conditions.settings import ConditionsSettings

    app = _hook_app(conditions_session_factory)
    await init_conditions_service(app)

    service = app.state.conditions_service
    client = app.state.conditions_http_client
    assert isinstance(service, ConditionsService)
    assert isinstance(client, httpx.AsyncClient)
    assert not client.is_closed
    defaults = ConditionsSettings()
    assert client.headers["User-Agent"] == defaults.user_agent
    assert client.timeout == httpx.Timeout(defaults.http_timeout_s)
    # 起動フックは外部に接続しない
    assert http_router.calls.call_count == 0

    await close_conditions_service(app)
    assert client.is_closed


@pytest.mark.anyio
async def test_each_app_gets_its_own_service_and_client(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    from app.conditions.feature import close_conditions_service, init_conditions_service

    first = _hook_app(conditions_session_factory)
    second = _hook_app(conditions_session_factory)
    await init_conditions_service(first)
    await init_conditions_service(second)
    try:
        assert first.state.conditions_service is not second.state.conditions_service
        assert first.state.conditions_http_client is not second.state.conditions_http_client
    finally:
        await close_conditions_service(first)
        await close_conditions_service(second)


@pytest.mark.anyio
async def test_shutdown_hook_without_startup_does_nothing() -> None:
    from app.conditions.feature import close_conditions_service

    await close_conditions_service(FastAPI())


@pytest.mark.anyio
async def test_startup_hook_fails_on_invalid_settings(
    conditions_session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.conditions.feature import init_conditions_service

    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_TTL_MINUTES", "30")
    app = _hook_app(conditions_session_factory)
    with pytest.raises(pydantic.ValidationError):
        await init_conditions_service(app)
    assert not hasattr(app.state, "conditions_service")


@pytest.mark.anyio
async def test_startup_hook_fails_on_broken_station_master(
    conditions_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from app.conditions.feature import init_conditions_service
    from app.conditions.stations import StationMasterError

    broken = tmp_path / "broken.csv"
    broken.write_text("code,name,lat,lon\nTK,東京,not-a-number,139.77\n", encoding="utf-8")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_STATION_MASTER_PATH", str(broken))
    app = _hook_app(conditions_session_factory)
    with pytest.raises(StationMasterError):
        await init_conditions_service(app)
    assert not hasattr(app.state, "conditions_http_client")


# --- アプリへの組み込みと依存の解決 ----------------------------------------------------------


def _probe_app(test_settings: Settings) -> FastAPI:
    """CONDITIONS_FEATURE を組み込み、依存で得たサービスを確認するルートを足したアプリ。"""
    from app.conditions.dependencies import get_conditions_service
    from app.conditions.feature import CONDITIONS_FEATURE
    from app.conditions.service import ConditionsService

    app = create_app(test_settings, [CONDITIONS_FEATURE])

    @app.get("/_probe/service")
    def probe(
        service: Annotated[ConditionsService, Depends(get_conditions_service)],
    ) -> dict[str, bool]:
        return {"is_state_service": service is app.state.conditions_service}

    return app


def test_app_startup_creates_cache_tables_and_resolves_dependency(
    test_settings: Settings, db_path: Path
) -> None:
    app = _probe_app(test_settings)
    assert not db_path.exists()
    with TestClient(app) as client:
        assert db_path.is_file()
        tables = inspect(app.state.engine).get_table_names()
        for table in CACHE_TABLES:
            assert table in tables

        response = client.get("/_probe/service")
        assert response.status_code == 200
        assert response.json() == {"is_state_service": True}

        http_client = app.state.conditions_http_client
        assert not http_client.is_closed

    # lifespan 終了で終了フックが httpx クライアントを閉じる
    assert http_client.is_closed


def test_dependency_override_replaces_service_with_http_mocked_one(
    test_settings: Settings,
    conditions_session_factory: sessionmaker[Session],
    sample_stations_csv: Path,
    fixed_clock: Callable[[], datetime],
    fixed_now: datetime,
    http_router: respx.MockRouter,
) -> None:
    from app.conditions.cache import ConditionsCache
    from app.conditions.clients.jma_tide import JmaTideTableClient
    from app.conditions.clients.open_meteo import OpenMeteoClient
    from app.conditions.dependencies import get_conditions_service
    from app.conditions.models import SourceState
    from app.conditions.service import ConditionsService
    from app.conditions.settings import ConditionsSettings
    from app.conditions.stations import TideStationRegistry

    # すべての外部要求を 500 で返す HTTP モック
    route = http_router.route().mock(return_value=httpx.Response(500))
    settings = ConditionsSettings()
    mocked_http = httpx.AsyncClient()
    mocked = ConditionsService(
        settings=settings,
        cache=ConditionsCache(conditions_session_factory),
        open_meteo=OpenMeteoClient(mocked_http, settings),
        jma=JmaTideTableClient(mocked_http, settings),
        stations=TideStationRegistry.from_csv(
            sample_stations_csv, settings.station_max_distance_km
        ),
        clock=fixed_clock,
    )

    app = _probe_app(test_settings)

    @app.get("/_probe/conditions")
    async def conditions_probe(
        service: Annotated[ConditionsService, Depends(get_conditions_service)],
    ) -> dict[str, object]:
        today = fixed_now.date()
        result = await service.get_conditions(
            lat=35.62, lon=139.78, start_date=today, end_date=today + timedelta(days=1)
        )
        return {
            "is_mocked": service is mocked,
            "states": sorted(status.state.value for status in result.sources),
        }

    app.dependency_overrides[get_conditions_service] = lambda: mocked
    try:
        with TestClient(app) as client:
            response = client.get("/_probe/conditions")
    finally:
        anyio.run(mocked_http.aclose)

    assert response.status_code == 200
    body = response.json()
    assert body["is_mocked"] is True
    assert body["states"] == sorted([SourceState.MISSING.value] * 3)
    assert route.call_count > 0


# --- パッケージの公開物 ------------------------------------------------------------------


def test_package_reexports_public_api() -> None:
    import app.conditions as conditions
    from app.conditions import attribution, models, service

    assert conditions.ConditionsService is service.ConditionsService
    assert conditions.get_attributions is attribution.get_attributions
    assert conditions.ConditionsQueryError is models.ConditionsQueryError
    for name in (
        "MarineConditions",
        "ConditionsQuery",
        "HourlyConditions",
        "DailyConditions",
        "TideInfo",
        "TideExtreme",
        "TideStationRef",
        "MarineGridPoint",
        "SourceStatus",
        "Attribution",
        "SourceKind",
        "SourceState",
        "TideSource",
        "TideDatum",
        "TidePhase",
        "StationSelection",
        "TideFallbackReason",
        "SCHEMA_VERSION",
    ):
        assert getattr(conditions, name) is getattr(models, name), name
        assert name in conditions.__all__
    assert len(conditions.get_attributions()) == 2
