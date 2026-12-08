"""core の設定・ロギング・日本時間・地理定数のテスト（1.8, 2.4, 2.10, 8.5, 8.6, 8.10）。"""

import logging
import re
import sys
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import Settings
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE, TIDE_STATION_CODE_PATTERN
from app.core.logging_config import configure_logging
from app.core.time import JST, ensure_aware, now_jst

# --- Settings -------------------------------------------------------------------------------


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LETSFISHING_APP_NAME", raising=False)
    monkeypatch.delenv("LETSFISHING_DATABASE_URL", raising=False)

    settings = Settings()

    assert settings.app_name == "LetsFishing"
    assert settings.database_url == "sqlite:///./data/letsfishing.db"


def test_settings_database_url_overridden_by_prefixed_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LETSFISHING_DATABASE_URL", "sqlite:///./tmp/other.db")
    monkeypatch.setenv("LETSFISHING_APP_NAME", "TestApp")

    settings = Settings()

    assert settings.database_url == "sqlite:///./tmp/other.db"
    assert settings.app_name == "TestApp"


def test_settings_ignores_unprefixed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LETSFISHING_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./tmp/unprefixed.db")

    settings = Settings()

    assert settings.database_url == "sqlite:///./data/letsfishing.db"


def test_settings_has_no_feature_specific_fields() -> None:
    # 機能固有の設定は各機能が LETSFISHING_<FEATURE>_ で持つ。core には共通項目だけを置く
    assert set(Settings.model_fields) == {"app_name", "database_url"}


# --- time -----------------------------------------------------------------------------------


def test_jst_is_asia_tokyo() -> None:
    assert ZoneInfo("Asia/Tokyo") == JST


def test_now_jst_is_aware_asia_tokyo() -> None:
    before = datetime.now(UTC)
    now = now_jst()
    after = datetime.now(UTC)

    assert now.tzinfo is not None
    assert now.tzinfo == JST
    assert now.utcoffset() == timedelta(hours=9)
    assert before <= now <= after


def test_ensure_aware_returns_aware_datetime_unchanged() -> None:
    dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=JST)
    assert ensure_aware(dt) is dt

    utc_dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert ensure_aware(utc_dt) is utc_dt


def test_ensure_aware_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        ensure_aware(datetime(2026, 1, 2, 3, 4, 5))


# --- geo ------------------------------------------------------------------------------------


def test_japan_ranges() -> None:
    assert JAPAN_LAT_RANGE == (20.0, 46.0)
    assert JAPAN_LON_RANGE == (122.0, 154.0)


@pytest.mark.parametrize("code", ["TK", "Q1", "00", "MO"])
def test_tide_station_code_pattern_accepts_two_upper_alnum(code: str) -> None:
    assert re.match(TIDE_STATION_CODE_PATTERN, code) is not None


@pytest.mark.parametrize("code", ["tk", "T", "TKY", "", "T-", "Tk", " TK"])
def test_tide_station_code_pattern_rejects_invalid(code: str) -> None:
    assert re.match(TIDE_STATION_CODE_PATTERN, code) is None


def test_tide_station_code_pattern_value() -> None:
    assert TIDE_STATION_CODE_PATTERN == r"^[A-Z0-9]{2}$"


# --- logging --------------------------------------------------------------------------------


@pytest.fixture
def clean_app_logger():
    logger = logging.getLogger("app")
    saved_handlers = list(logger.handlers)
    saved_level = logger.level
    saved_propagate = logger.propagate
    for handler in saved_handlers:
        logger.removeHandler(handler)
    yield logger
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    for handler in saved_handlers:
        logger.addHandler(handler)
    logger.setLevel(saved_level)
    logger.propagate = saved_propagate


def test_configure_logging_sets_info_stderr_handler(clean_app_logger: logging.Logger) -> None:
    configure_logging()

    assert clean_app_logger.level == logging.INFO
    stream_handlers = [h for h in clean_app_logger.handlers if isinstance(h, logging.StreamHandler)]
    assert len(stream_handlers) == 1
    assert stream_handlers[0].stream is sys.stderr
    # app.* の子ロガーは app ロガー経由で出力される
    assert logging.getLogger("app.spots.service").getEffectiveLevel() == logging.INFO


def test_configure_logging_is_idempotent(clean_app_logger: logging.Logger) -> None:
    configure_logging()
    configure_logging()
    configure_logging()

    assert len(clean_app_logger.handlers) == 1


def test_configure_logging_emits_app_child_logs_to_stderr(
    clean_app_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    # capsys は sys.stderr を差し替えるため、ハンドラの出力先を現在の stderr に合わせ直す
    clean_app_logger.handlers[0].setStream(sys.stderr)

    logging.getLogger("app.core.test").info("hello-info")
    logging.getLogger("app.core.test").debug("hidden-debug")

    err = capsys.readouterr().err
    assert "hello-info" in err
    assert "hidden-debug" not in err
