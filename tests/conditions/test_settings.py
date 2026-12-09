"""ConditionsSettings の単体テスト（要件 3.3, 4.3, 7.2, 7.5, 7.6, 8.3）。"""

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

import app.conditions
from app.conditions.settings import ConditionsSettings, load_conditions_settings
from app.core.config import Settings

_ENV_PREFIX = "LETSFISHING_CONDITIONS_"


@pytest.fixture(autouse=True)
def _clear_conditions_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """実行環境に残った LETSFISHING_CONDITIONS_* が既定値の検証を乱さないようにする。"""

    for name in list(os.environ):
        if name.upper().startswith(_ENV_PREFIX):
            monkeypatch.delenv(name, raising=False)


def test_defaults_match_design() -> None:
    settings = ConditionsSettings()

    assert settings.forecast_ttl_minutes == 120
    assert settings.max_stale_minutes == 720
    assert settings.tide_not_found_ttl_hours == 24
    assert settings.far_grid_threshold_km == 5.0
    assert settings.station_max_distance_km == 50.0
    assert settings.http_timeout_s == 10.0
    assert settings.cache_coord_decimals == 2
    assert settings.forecast_base_url == "https://api.open-meteo.com/v1/forecast"
    assert settings.marine_base_url == "https://marine-api.open-meteo.com/v1/marine"
    assert settings.jma_tide_base_url == "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt"
    assert settings.user_agent == "LetsFishing/0.1 (personal non-commercial)"


def test_station_master_path_defaults_to_packaged_csv() -> None:
    settings = ConditionsSettings()

    package_dir = Path(app.conditions.__file__).resolve().parent
    assert isinstance(settings.station_master_path, Path)
    assert settings.station_master_path == package_dir / "data" / "tide_stations.csv"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("forecast_ttl_minutes", 30),  # 1 時間未満
        ("forecast_ttl_minutes", 59),
        ("forecast_ttl_minutes", 181),  # 3 時間超
        ("max_stale_minutes", -1),
        ("tide_not_found_ttl_hours", 0),
        ("far_grid_threshold_km", 0),
        ("station_max_distance_km", 0),
        ("http_timeout_s", 0),
        ("http_timeout_s", 10.5),  # 上限 10 秒
        ("cache_coord_decimals", 0),
        ("cache_coord_decimals", 5),
    ],
)
def test_out_of_range_values_are_rejected(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        ConditionsSettings(**{field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("forecast_ttl_minutes", 60),
        ("forecast_ttl_minutes", 180),
        ("max_stale_minutes", 0),
        ("http_timeout_s", 10.0),
        ("cache_coord_decimals", 1),
        ("cache_coord_decimals", 4),
    ],
)
def test_boundary_values_are_accepted(field: str, value: float) -> None:
    settings = ConditionsSettings(**{field: value})

    assert getattr(settings, field) == value


def test_env_vars_with_prefix_override_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    master = tmp_path / "stations.csv"
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_TTL_MINUTES", "90")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_MAX_STALE_MINUTES", "360")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_TIDE_NOT_FOUND_TTL_HOURS", "12")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FAR_GRID_THRESHOLD_KM", "3.5")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_STATION_MAX_DISTANCE_KM", "30")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_HTTP_TIMEOUT_S", "5")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_CACHE_COORD_DECIMALS", "3")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_BASE_URL", "http://forecast.test/v1")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_MARINE_BASE_URL", "http://marine.test/v1")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_JMA_TIDE_BASE_URL", "http://jma.test/txt")
    monkeypatch.setenv("LETSFISHING_CONDITIONS_STATION_MASTER_PATH", str(master))
    monkeypatch.setenv("LETSFISHING_CONDITIONS_USER_AGENT", "Test/1.0")

    settings = load_conditions_settings()

    assert settings.forecast_ttl_minutes == 90
    assert settings.max_stale_minutes == 360
    assert settings.tide_not_found_ttl_hours == 12
    assert settings.far_grid_threshold_km == 3.5
    assert settings.station_max_distance_km == 30.0
    assert settings.http_timeout_s == 5.0
    assert settings.cache_coord_decimals == 3
    assert settings.forecast_base_url == "http://forecast.test/v1"
    assert settings.marine_base_url == "http://marine.test/v1"
    assert settings.jma_tide_base_url == "http://jma.test/txt"
    assert settings.station_master_path == master
    assert settings.user_agent == "Test/1.0"


def test_out_of_range_env_var_fails_on_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_TTL_MINUTES", "30")

    with pytest.raises(ValidationError):
        load_conditions_settings()


def test_unprefixed_env_vars_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORECAST_TTL_MINUTES", "90")
    monkeypatch.setenv("LETSFISHING_FORECAST_TTL_MINUTES", "90")

    assert load_conditions_settings().forecast_ttl_minutes == 120


def test_core_settings_unaffected_by_conditions_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """機能固有の環境変数があっても core の Settings は読み込めて、値が混ざらない。"""
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_TTL_MINUTES", "90")

    core = Settings()

    assert not hasattr(core, "forecast_ttl_minutes")
    assert not hasattr(core, "conditions_forecast_ttl_minutes")


def test_load_returns_fresh_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    first = load_conditions_settings()
    monkeypatch.setenv("LETSFISHING_CONDITIONS_FORECAST_TTL_MINUTES", "150")
    second = load_conditions_settings()

    assert first.forecast_ttl_minutes == 120
    assert second.forecast_ttl_minutes == 150
