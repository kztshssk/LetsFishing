"""比較機能のパッケージ骨格とテスト基盤の検証（タスク 1.1、要件 7.4, 11.2, 11.3）。

- パッケージと、テンプレート・静的ファイルの置き場が存在すること
- ファクトリが上流の DTO 検証（aware 時刻、日数×24 行、ソース 3 件）を通る値を返すこと
  （気象庁潮位・代替潮位・潮汐なし、遠方格子点、ソース欠損、古いデータの各パターン）
- フェイクの条件データサービスが呼び出し回数・引数・同時実行数の最大値を記録し、
  固定時計の「今日」で期間を検証すること
- テストから実ネットワークに出ないこと
"""

import importlib
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
import respx

from app.conditions.models import (
    SCHEMA_VERSION,
    ConditionsQueryError,
    MarineConditions,
    SourceKind,
    SourceState,
    TideFallbackReason,
    TideSource,
)
from app.core.templating import discover_template_dirs
from app.core.time import JST
from app.spots.models import SpotDTO, SpotType

# --- パッケージ骨格 ---------------------------------------------------------


def _comparison_dir() -> Path:
    module = importlib.import_module("app.comparison")
    assert module.__file__ is not None
    return Path(module.__file__).resolve().parent


def test_comparison_package_is_importable() -> None:
    module = importlib.import_module("app.comparison")
    assert module.__name__ == "app.comparison"


def test_comparison_template_and_static_dirs_exist() -> None:
    package_dir = _comparison_dir()
    assert (package_dir / "templates" / "comparison").is_dir()
    assert (package_dir / "templates" / "comparison" / "partials").is_dir()
    assert (package_dir / "static").is_dir()


def test_comparison_templates_are_discovered_by_core() -> None:
    package_dir = _comparison_dir()
    dirs = discover_template_dirs(package_dir.parent)
    assert package_dir / "templates" in dirs


# --- 固定時計 ---------------------------------------------------------------


def test_fixed_clock_returns_jst_aware_now(
    fixed_clock: Callable[[], datetime], fixed_now: datetime, today: date
) -> None:
    now = fixed_clock()
    assert now == fixed_now
    assert now.tzinfo is not None and now.utcoffset() == timedelta(hours=9)
    assert today == fixed_now.astimezone(JST).date()


def test_anyio_backend_is_asyncio(anyio_backend: str) -> None:
    assert anyio_backend == "asyncio"


# --- 釣り場ファクトリ -------------------------------------------------------


def test_make_spot_returns_valid_dto_with_overrides(make_spot: Callable[..., SpotDTO]) -> None:
    first = make_spot()
    second = make_spot(name="磯の釣り場", spot_type=SpotType.ROCKY, tide_station_override="TK")
    assert isinstance(first, SpotDTO)
    assert first.id != second.id
    assert (first.lat, first.lon) != (second.lat, second.lon)
    assert first.is_comparison_target is True
    assert second.name == "磯の釣り場"
    assert second.spot_type is SpotType.ROCKY
    assert second.tide_station_override == "TK"
    assert SpotDTO.model_validate(second.model_dump()) == second


# --- 条件データファクトリ ---------------------------------------------------


def _assert_upstream_invariants(conditions: MarineConditions, start: date, days: int) -> None:
    # 上流の検証をもう一度通す（naive 時刻などがあればここで失敗する）
    revalidated = MarineConditions.model_validate(conditions.model_dump())
    assert revalidated == conditions
    assert conditions.schema_version == SCHEMA_VERSION
    assert conditions.timezone == "Asia/Tokyo"
    assert conditions.query.start_date == start
    assert conditions.query.end_date == start + timedelta(days=days - 1)
    assert len(conditions.hourly) == days * 24
    times = [row.time for row in conditions.hourly]
    assert times == sorted(times)
    assert all(t.utcoffset() == timedelta(hours=9) for t in times)
    assert times[0] == datetime(start.year, start.month, start.day, 0, tzinfo=JST)
    assert [d.date for d in conditions.daily] == [start + timedelta(days=i) for i in range(days)]
    assert [s.source for s in conditions.sources] == [
        SourceKind.FORECAST,
        SourceKind.MARINE,
        SourceKind.TIDE,
    ]
    assert conditions.generated_at.utcoffset() == timedelta(hours=9)


def test_make_conditions_default_is_jma_tide(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    conditions = make_conditions()
    _assert_upstream_invariants(conditions, today, 4)
    assert conditions.tide.source is TideSource.JMA
    assert conditions.tide.datum_label_ja == "潮位表基準面"
    assert conditions.tide.fallback_reason is None
    tide_status = conditions.sources[2]
    assert tide_status.state is SourceState.OK
    assert tide_status.fetched_at is None  # 既知の不足（気象庁の潮位の取得時刻は None）
    assert all(s.state is SourceState.OK and not s.is_stale for s in conditions.sources)
    extremes = [e for d in conditions.daily for e in (*d.high_tides, *d.low_tides)]
    assert extremes and not any(e.estimated for e in extremes)
    assert [a.provider for a in conditions.attributions] == ["open_meteo", "jma"]
    assert conditions.marine_grid is not None and conditions.marine_grid.is_far is False
    assert all(
        row.wind_speed_ms is not None and row.tide_cm is not None for row in conditions.hourly
    )


def test_make_conditions_fallback_tide(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    conditions = make_conditions(tide="fallback")
    _assert_upstream_invariants(conditions, today, 4)
    assert conditions.tide.source is TideSource.OPEN_METEO
    assert conditions.tide.datum_label_ja == "平均海面"
    assert conditions.tide.fallback_reason is TideFallbackReason.NO_STATION_IN_RANGE
    assert conditions.sources[2].state is SourceState.FALLBACK
    extremes = [e for d in conditions.daily for e in (*d.high_tides, *d.low_tides)]
    assert extremes and all(e.estimated for e in extremes)
    assert [a.provider for a in conditions.attributions] == ["open_meteo"]


def test_make_conditions_without_tide(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    conditions = make_conditions(tide="none")
    _assert_upstream_invariants(conditions, today, 4)
    assert conditions.tide.source is None and conditions.tide.datum is None
    assert conditions.sources[2].state is SourceState.MISSING
    assert all(not d.high_tides and not d.low_tides for d in conditions.daily)
    assert all(row.tide_cm is None for row in conditions.hourly)


def test_make_conditions_far_grid(make_conditions: Callable[..., MarineConditions]) -> None:
    conditions = make_conditions(far_grid_km=12.3)
    assert conditions.marine_grid is not None
    assert conditions.marine_grid.is_far is True
    assert conditions.marine_grid.distance_km == pytest.approx(12.3)
    assert conditions.marine_grid.distance_km >= conditions.marine_grid.far_threshold_km


def test_make_conditions_missing_sources(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    conditions = make_conditions(missing={SourceKind.FORECAST, SourceKind.MARINE})
    _assert_upstream_invariants(conditions, today, 4)
    states = {s.source: s.state for s in conditions.sources}
    assert states[SourceKind.FORECAST] is SourceState.MISSING
    assert states[SourceKind.MARINE] is SourceState.MISSING
    assert conditions.marine_grid is None
    assert all(
        row.wind_speed_ms is None
        and row.precipitation_mm is None
        and row.weather_code is None
        and row.wave_height_m is None
        for row in conditions.hourly
    )


def test_make_conditions_stale_sources(
    make_conditions: Callable[..., MarineConditions], fixed_now: datetime
) -> None:
    conditions = make_conditions(stale={SourceKind.MARINE})
    marine = conditions.sources[1]
    assert marine.is_stale is True
    assert marine.fetched_at is not None and marine.fetched_at < fixed_now
    assert conditions.sources[0].is_stale is False


def test_make_conditions_value_overrides(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    at = datetime(today.year, today.month, today.day, 6, tzinfo=JST)
    conditions = make_conditions(
        start_date=today + timedelta(days=1),
        days=2,
        hourly={"wave_height_m": 2.5},
        hourly_overrides={at + timedelta(days=1): {"wind_speed_ms": None}},
        daily_overrides={today + timedelta(days=1): {"tide_phase": None}},
    )
    _assert_upstream_invariants(conditions, today + timedelta(days=1), 2)
    assert all(row.wave_height_m == 2.5 for row in conditions.hourly)
    assert conditions.hourly[6].wind_speed_ms is None
    assert conditions.hourly[7].wind_speed_ms is not None
    assert conditions.daily[0].tide_phase is None


# --- フェイクの条件データサービス -------------------------------------------


@pytest.mark.anyio
async def test_fake_records_calls_and_returns_conditions(
    fake_conditions: Any, make_spot: Callable[..., SpotDTO], today: date
) -> None:
    spot = make_spot(tide_station_override="TK")
    result = await fake_conditions.get_conditions(
        lat=spot.lat,
        lon=spot.lon,
        start_date=today,
        end_date=today + timedelta(days=3),
        tide_station_code=spot.tide_station_override,
    )
    assert isinstance(result, MarineConditions)
    assert result.query.lat == spot.lat and result.query.tide_station_code == "TK"
    assert fake_conditions.call_count == 1
    call = fake_conditions.calls[0]
    assert (call.lat, call.lon, call.start_date, call.end_date, call.tide_station_code) == (
        spot.lat,
        spot.lon,
        today,
        today + timedelta(days=3),
        "TK",
    )


@pytest.mark.anyio
async def test_fake_tracks_max_concurrency(
    fake_conditions: Any, make_spot: Callable[..., SpotDTO], today: date
) -> None:
    fake_conditions.delay_s = 0.02
    spots = [make_spot() for _ in range(3)]

    async def call(spot: SpotDTO) -> None:
        await fake_conditions.get_conditions(
            lat=spot.lat, lon=spot.lon, start_date=today, end_date=today + timedelta(days=3)
        )

    async with anyio.create_task_group() as tg:
        for spot in spots:
            tg.start_soon(call, spot)

    assert fake_conditions.call_count == 3
    assert fake_conditions.max_concurrency == 3
    assert fake_conditions.active == 0


@pytest.mark.anyio
async def test_fake_returns_configured_result_or_raises(
    fake_conditions: Any,
    make_spot: Callable[..., SpotDTO],
    make_conditions: Callable[..., MarineConditions],
    today: date,
) -> None:
    ok_spot, error_spot = make_spot(), make_spot()
    custom = make_conditions(tide="none")
    fake_conditions.set_result(ok_spot, custom)
    fake_conditions.set_result(error_spot, RuntimeError("boom"))
    end = today + timedelta(days=3)

    result = await fake_conditions.get_conditions(
        lat=ok_spot.lat, lon=ok_spot.lon, start_date=today, end_date=end
    )
    assert result is custom
    with pytest.raises(RuntimeError, match="boom"):
        await fake_conditions.get_conditions(
            lat=error_spot.lat, lon=error_spot.lon, start_date=today, end_date=end
        )
    assert fake_conditions.call_count == 2


@pytest.mark.anyio
async def test_fake_validates_window_with_fixed_clock(
    fake_conditions: Any, make_spot: Callable[..., SpotDTO], today: date
) -> None:
    spot = make_spot()
    with pytest.raises(ConditionsQueryError) as excinfo:
        await fake_conditions.get_conditions(
            lat=spot.lat,
            lon=spot.lon,
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=2),
        )
    assert excinfo.value.code == "date_out_of_range"
    with pytest.raises(ConditionsQueryError) as excinfo:
        await fake_conditions.get_conditions(
            lat=spot.lat, lon=spot.lon, start_date=today, end_date=today + timedelta(days=4)
        )
    assert excinfo.value.code == "date_out_of_range"
    # 失敗した呼び出しも記録する（要求回数の検証に使う）
    assert fake_conditions.call_count == 2


@pytest.mark.anyio
async def test_fake_today_follows_the_shared_clock(
    fake_conditions: Any, make_spot: Callable[..., SpotDTO], today: date, set_now: Any
) -> None:
    """時計を翌日に進めると、フェイクの「今日」も進む（午前 0 時をまたぐ場合の再現）。"""
    spot = make_spot()
    set_now(datetime(today.year, today.month, today.day, 0, 0, tzinfo=JST) + timedelta(days=1))
    with pytest.raises(ConditionsQueryError) as excinfo:
        await fake_conditions.get_conditions(
            lat=spot.lat, lon=spot.lon, start_date=today, end_date=today + timedelta(days=3)
        )
    assert excinfo.value.code == "date_out_of_range"


# --- ネットワーク遮断 -------------------------------------------------------


def test_network_is_blocked_in_comparison_tests() -> None:
    with pytest.raises(respx.models.AllMockedAssertionError):
        httpx.get("https://api.open-meteo.com/v1/forecast")
