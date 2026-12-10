"""ConditionsCache（キャッシュテーブルの読み書き・鮮度判定）のテスト。

一時ファイル SQLite（``conditions_session_factory``）を使う。``app.conditions.orm`` は
``init_db`` より前にインポートしておく必要があるため、本モジュールの先頭でインポートする。
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

import app.conditions.orm  # noqa: F401  キャッシュテーブルを Base に登録する
from app.conditions.cache import (
    ConditionsCache,
    ForecastCacheEntry,
    Freshness,
    TideTableCacheEntry,
    coord_key,
    evaluate_freshness,
    tide_not_found_active,
)
from app.conditions.models import SourceKind
from app.core.time import JST

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)
TTL = timedelta(minutes=120)
MAX_STALE = timedelta(minutes=720)
WINDOW_START = date(2026, 12, 9)
WINDOW_END = date(2026, 12, 12)


def _forecast_entry(
    *,
    source: SourceKind = SourceKind.FORECAST,
    fetched_at: datetime = NOW,
    body: str = '{"hourly": {}}',
    window_start: date = WINDOW_START,
    window_end: date = WINDOW_END,
) -> ForecastCacheEntry:
    return ForecastCacheEntry(
        source=source,
        lat_key_e=3569,
        lon_key_e=13978,
        window_start=window_start,
        window_end=window_end,
        fetched_at=fetched_at,
        body=body,
    )


# --- テーブル定義 ---------------------------------------------------------------


def test_tables_are_created_with_expected_columns_and_keys(conditions_engine) -> None:
    inspector = inspect(conditions_engine)
    tables = set(inspector.get_table_names())
    assert {"conditions_forecast_cache", "conditions_tide_table_cache"} <= tables

    forecast_cols = {c["name"]: c for c in inspector.get_columns("conditions_forecast_cache")}
    assert set(forecast_cols) == {
        "source",
        "lat_key_e",
        "lon_key_e",
        "window_start",
        "window_end",
        "fetched_at",
        "body",
    }
    assert inspector.get_pk_constraint("conditions_forecast_cache")["constrained_columns"] == [
        "source",
        "lat_key_e",
        "lon_key_e",
    ]
    for name in ("window_start", "window_end", "fetched_at", "body"):
        assert forecast_cols[name]["nullable"] is False

    tide_cols = {c["name"]: c for c in inspector.get_columns("conditions_tide_table_cache")}
    assert set(tide_cols) == {"station_code", "year", "status", "fetched_at", "body"}
    assert inspector.get_pk_constraint("conditions_tide_table_cache")["constrained_columns"] == [
        "station_code",
        "year",
    ]
    assert tide_cols["status"]["nullable"] is False
    assert tide_cols["fetched_at"]["nullable"] is False
    assert tide_cols["body"]["nullable"] is True


# --- キャッシュキー -------------------------------------------------------------


def test_coord_key_is_derived_from_round_coord() -> None:
    # 生の round(35.685 * 100) は 3568 になるが、round_coord（10 進の四捨五入）経由なら 3569
    assert coord_key(35.685, 2) == 3569
    assert coord_key(139.775, 2) == 13978
    assert coord_key(35.6849, 2) == 3568
    assert coord_key(35.0, 2) == 3500
    assert coord_key(35.685, 3) == 35685


# --- 予報キャッシュの読み書き -------------------------------------------------------


def test_forecast_put_and_get_from_another_instance(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    entry = _forecast_entry()
    ConditionsCache(conditions_session_factory).put_forecast(entry)

    loaded = ConditionsCache(conditions_session_factory).get_forecast(
        SourceKind.FORECAST, 3569, 13978
    )
    assert loaded == entry
    assert loaded is not None
    assert loaded.fetched_at.tzinfo is not None
    assert loaded.fetched_at.utcoffset() == timedelta(hours=9)
    assert isinstance(loaded.source, SourceKind)


def test_forecast_get_returns_none_when_missing(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    assert cache.get_forecast(SourceKind.FORECAST, 3569, 13978) is None


def test_forecast_put_overwrites_same_key(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    cache.put_forecast(_forecast_entry(body="old"))
    newer = _forecast_entry(
        body="new",
        fetched_at=NOW + timedelta(hours=3),
        window_start=date(2026, 12, 10),
        window_end=date(2026, 12, 13),
    )
    cache.put_forecast(newer)
    assert cache.get_forecast(SourceKind.FORECAST, 3569, 13978) == newer


def test_forecast_and_marine_are_separate_keys(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    forecast = _forecast_entry(source=SourceKind.FORECAST, body="f")
    marine = _forecast_entry(source=SourceKind.MARINE, body="m")
    cache.put_forecast(forecast)
    cache.put_forecast(marine)
    assert cache.get_forecast(SourceKind.FORECAST, 3569, 13978) == forecast
    assert cache.get_forecast(SourceKind.MARINE, 3569, 13978) == marine
    assert cache.get_forecast(SourceKind.FORECAST, 3569, 13979) is None


def test_forecast_fetched_at_in_other_timezone_is_restored_as_same_instant(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    utc_time = datetime(2026, 12, 9, 0, 0, tzinfo=UTC)
    cache.put_forecast(_forecast_entry(fetched_at=utc_time))
    loaded = cache.get_forecast(SourceKind.FORECAST, 3569, 13978)
    assert loaded is not None
    assert loaded.fetched_at == utc_time
    assert loaded.fetched_at.utcoffset() == timedelta(hours=9)


def test_forecast_put_rejects_naive_fetched_at(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    with pytest.raises(Exception, match="naive"):
        cache.put_forecast(_forecast_entry(fetched_at=datetime(2026, 12, 9, 9, 0)))
    assert cache.get_forecast(SourceKind.FORECAST, 3569, 13978) is None


def test_forecast_put_rejects_tide_source(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    with pytest.raises(ValueError):
        cache.put_forecast(_forecast_entry(source=SourceKind.TIDE))


# --- 潮位表キャッシュの読み書き -------------------------------------------------------


def test_tide_table_put_and_get_ok_from_another_instance(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    entry = TideTableCacheEntry(
        station_code="TK", year=2026, status="ok", fetched_at=NOW, body="line1\nline2\n"
    )
    ConditionsCache(conditions_session_factory).put_tide_table(entry)
    loaded = ConditionsCache(conditions_session_factory).get_tide_table("TK", 2026)
    assert loaded == entry
    assert loaded is not None
    assert loaded.fetched_at.utcoffset() == timedelta(hours=9)


def test_tide_table_not_found_overwritten_by_ok(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    cache = ConditionsCache(conditions_session_factory)
    cache.put_tide_table(
        TideTableCacheEntry(
            station_code="TK", year=2027, status="not_found", fetched_at=NOW, body=None
        )
    )
    loaded = cache.get_tide_table("TK", 2027)
    assert loaded is not None
    assert loaded.status == "not_found"
    assert loaded.body is None

    ok = TideTableCacheEntry(
        station_code="TK", year=2027, status="ok", fetched_at=NOW + timedelta(days=1), body="x"
    )
    cache.put_tide_table(ok)
    assert cache.get_tide_table("TK", 2027) == ok
    assert cache.get_tide_table("TK", 2026) is None
    assert cache.get_tide_table("QS", 2027) is None


def test_tide_table_entry_validates_status_and_body() -> None:
    with pytest.raises(ValueError):
        TideTableCacheEntry(station_code="TK", year=2026, status="ok", fetched_at=NOW, body=None)
    with pytest.raises(ValueError):
        TideTableCacheEntry(
            station_code="TK", year=2026, status="not_found", fetched_at=NOW, body="x"
        )
    with pytest.raises(ValueError):
        TideTableCacheEntry(
            station_code="TK",
            year=2026,
            status="error",  # type: ignore[arg-type]
            fetched_at=NOW,
            body=None,
        )


# --- 鮮度判定 -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(0), Freshness.FRESH),
        (TTL, Freshness.FRESH),
        (TTL + timedelta(seconds=1), Freshness.STALE_USABLE),
        (TTL + MAX_STALE, Freshness.STALE_USABLE),
        (TTL + MAX_STALE + timedelta(seconds=1), Freshness.UNUSABLE),
    ],
)
def test_evaluate_freshness_age_boundaries(age: timedelta, expected: Freshness) -> None:
    entry = _forecast_entry(fetched_at=NOW - age)
    result = evaluate_freshness(entry, NOW, date(2026, 12, 9), date(2026, 12, 10), TTL, MAX_STALE)
    assert result is expected


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (WINDOW_START, WINDOW_END, Freshness.FRESH),  # 窓と一致
        (date(2026, 12, 10), date(2026, 12, 11), Freshness.FRESH),  # 窓の内側
        (date(2026, 12, 8), date(2026, 12, 9), Freshness.UNUSABLE),  # 開始が窓より前
        (date(2026, 12, 12), date(2026, 12, 13), Freshness.UNUSABLE),  # 終了が窓より後
    ],
)
def test_evaluate_freshness_window_coverage(start: date, end: date, expected: Freshness) -> None:
    entry = _forecast_entry(fetched_at=NOW)
    assert evaluate_freshness(entry, NOW, start, end, TTL, MAX_STALE) is expected


def test_evaluate_freshness_not_covering_is_unusable_even_if_stale_window() -> None:
    entry = _forecast_entry(fetched_at=NOW - TTL - timedelta(minutes=1))
    result = evaluate_freshness(entry, NOW, date(2026, 12, 12), date(2026, 12, 13), TTL, MAX_STALE)
    assert result is Freshness.UNUSABLE


def test_evaluate_freshness_compares_instants_across_timezones() -> None:
    # 取得時刻が UTC 表記でも、同じ瞬間として経過時間を計算する
    entry = _forecast_entry(fetched_at=(NOW - TTL).astimezone(UTC))
    result = evaluate_freshness(entry, NOW, WINDOW_START, WINDOW_END, TTL, MAX_STALE)
    assert result is Freshness.FRESH


def test_evaluate_freshness_rejects_naive_now() -> None:
    entry = _forecast_entry()
    with pytest.raises(ValueError):
        evaluate_freshness(
            entry, datetime(2026, 12, 9, 9, 0), WINDOW_START, WINDOW_END, TTL, MAX_STALE
        )


# --- 404 記録の有効判定 -----------------------------------------------------------


def _not_found(fetched_at: datetime) -> TideTableCacheEntry:
    return TideTableCacheEntry(
        station_code="TK", year=2027, status="not_found", fetched_at=fetched_at, body=None
    )


def test_tide_not_found_active_until_ttl_then_inactive() -> None:
    ttl = timedelta(hours=24)
    entry = _not_found(NOW)
    assert tide_not_found_active(entry, NOW, ttl) is True
    assert tide_not_found_active(entry, NOW + timedelta(hours=23, minutes=59), ttl) is True
    assert tide_not_found_active(entry, NOW + ttl, ttl) is False
    assert tide_not_found_active(entry, NOW + timedelta(hours=25), ttl) is False


def test_tide_not_found_active_is_false_for_ok_entry() -> None:
    entry = TideTableCacheEntry(station_code="TK", year=2026, status="ok", fetched_at=NOW, body="x")
    assert tide_not_found_active(entry, NOW, timedelta(hours=24)) is False


def test_tide_not_found_expires_after_reload_from_db(
    conditions_session_factory: sessionmaker[Session],
) -> None:
    ConditionsCache(conditions_session_factory).put_tide_table(_not_found(NOW))
    loaded = ConditionsCache(conditions_session_factory).get_tide_table("TK", 2027)
    assert loaded is not None
    ttl = timedelta(hours=24)
    assert tide_not_found_active(loaded, NOW + timedelta(hours=1), ttl) is True
    assert tide_not_found_active(loaded, NOW + timedelta(hours=24), ttl) is False
