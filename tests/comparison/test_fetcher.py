"""ConditionsFetcher（並行数の上限・順序保持・失敗の隔離）の単体テスト（7.4, 11.2, 11.3）。"""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from app.comparison.fetcher import (
    FETCH_FAILED_MESSAGE,
    ConditionsProvider,
    SpotFetchResult,
    fetch_conditions_for_spots,
)
from app.conditions.models import ConditionsQueryError, MarineConditions
from app.core.time import JST
from app.spots.models import SpotDTO

pytestmark = pytest.mark.anyio

MakeSpot = Callable[..., SpotDTO]


def test_fake_satisfies_protocol(fake_conditions: Any) -> None:
    provider: ConditionsProvider = fake_conditions
    assert callable(provider.get_conditions)


async def test_concurrency_never_exceeds_limit(
    fake_conditions: Any, make_spot: MakeSpot, today: date
) -> None:
    fake_conditions.delay_s = 0.02
    spots = [make_spot() for _ in range(10)]

    results = await fetch_conditions_for_spots(fake_conditions, spots, today, 4)

    assert fake_conditions.max_concurrency == 4  # 並行に要求し、上限 4 を超えない
    assert fake_conditions.call_count == 10
    assert all(r.conditions is not None and r.error_message is None for r in results)


async def test_concurrency_limit_one_is_sequential(
    fake_conditions: Any, make_spot: MakeSpot, today: date
) -> None:
    fake_conditions.delay_s = 0.01
    spots = [make_spot() for _ in range(3)]

    await fetch_conditions_for_spots(fake_conditions, spots, today, 1)

    assert fake_conditions.max_concurrency == 1


async def test_results_preserve_input_order(
    fake_conditions: Any, make_spot: MakeSpot, make_conditions: Any, today: date
) -> None:
    fake_conditions.delay_s = 0.01
    spots = [make_spot() for _ in range(6)]
    expected: list[MarineConditions] = []
    for spot in spots:
        conditions = make_conditions(lat=spot.lat, lon=spot.lon)
        fake_conditions.set_result(spot, conditions)
        expected.append(conditions)

    results = await fetch_conditions_for_spots(fake_conditions, spots, today, 2)

    assert [r.spot for r in results] == spots
    assert [r.conditions for r in results] == expected
    assert all(isinstance(r, SpotFetchResult) for r in results)


async def test_each_spot_requested_once_with_fixed_window_and_override(
    fake_conditions: Any, make_spot: MakeSpot, today: date
) -> None:
    plain = make_spot()
    overridden = make_spot(tide_station_override="QS")

    await fetch_conditions_for_spots(fake_conditions, [plain, overridden], today, 4)

    assert fake_conditions.call_count == 2
    for spot, code in ((plain, None), (overridden, "QS")):
        calls = fake_conditions.calls_for(spot)
        assert len(calls) == 1
        call = calls[0]
        assert (call.lat, call.lon) == (spot.lat, spot.lon)
        assert call.start_date == today
        assert call.end_date == today + timedelta(days=3)
        assert call.tide_station_code == code


async def test_failures_are_isolated_per_spot(
    fake_conditions: Any,
    make_spot: MakeSpot,
    today: date,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spots = [make_spot() for _ in range(4)]
    fake_conditions.set_result(
        spots[1], ConditionsQueryError("invalid_station_code", "bad station code")
    )
    fake_conditions.set_result(spots[2], RuntimeError("boom"))

    with caplog.at_level(logging.WARNING, logger="app.comparison"):
        results = await fetch_conditions_for_spots(fake_conditions, spots, today, 4)

    assert [r.spot for r in results] == spots
    for index in (0, 3):
        assert results[index].conditions is not None
        assert results[index].error_message is None
    for index in (1, 2):
        assert results[index].conditions is None
        assert results[index].error_message == FETCH_FAILED_MESSAGE
    # リトライしない
    assert fake_conditions.call_count == 4

    # 想定外の例外だけを WARNING（スタックトレース付き）で記録する
    warnings = [r for r in caplog.records if r.name == "app.comparison"]
    assert len(warnings) == 1
    assert warnings[0].levelno == logging.WARNING
    assert warnings[0].exc_info is not None
    assert isinstance(warnings[0].exc_info[1], RuntimeError)


async def test_date_out_of_range_after_midnight_becomes_failed_row(
    fake_conditions: Any,
    make_spot: MakeSpot,
    today: date,
    set_now: Callable[[datetime], None],
) -> None:
    # 比較側で「今日」を求めた後に条件データ側の時計が翌日になった（午前 0 時またぎ）
    set_now(datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=JST))
    spots = [make_spot(), make_spot()]

    results = await fetch_conditions_for_spots(fake_conditions, spots, today, 4)

    assert [r.conditions for r in results] == [None, None]
    assert [r.error_message for r in results] == [FETCH_FAILED_MESSAGE] * 2
    assert fake_conditions.call_count == 2  # 特別な再試行はしない


async def test_date_out_of_range_for_one_spot_does_not_affect_others(
    fake_conditions: Any, make_spot: MakeSpot, today: date
) -> None:
    spots = [make_spot(), make_spot(), make_spot()]
    fake_conditions.set_result(
        spots[0], ConditionsQueryError("date_out_of_range", "period out of range")
    )

    results = await fetch_conditions_for_spots(fake_conditions, spots, today, 4)

    assert results[0].conditions is None
    assert results[0].error_message == FETCH_FAILED_MESSAGE
    assert all(r.conditions is not None for r in results[1:])


async def test_empty_spots_returns_empty_list(fake_conditions: Any, today: date) -> None:
    assert await fetch_conditions_for_spots(fake_conditions, [], today, 4) == []
    assert fake_conditions.call_count == 0
