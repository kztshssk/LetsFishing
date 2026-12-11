"""TideView（満干の時刻列からの潮の動きの判定）の単体テスト（3.1, 4.2）。"""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest

from app.comparison.tide_view import (
    ExtremeKind,
    ExtremePoint,
    TideMovement,
    classify_tide_movement,
    extremes_from_daily,
)
from app.conditions.models import DailyConditions, MarineConditions, TideExtreme
from app.core.time import JST

NEAR = 30


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=JST)


def _point(at: datetime, kind: ExtremeKind, tide_cm: float = 100.0) -> ExtremePoint:
    return ExtremePoint(time=at, kind=kind, tide_cm=tide_cm, estimated=False)


DAY = date(2026, 12, 10)
# 干潮 00:20 / 満潮 06:20 / 干潮 12:20 / 満潮 18:20
SAMPLE = (
    _point(_at(DAY, 0, 20), ExtremeKind.LOW, 20.0),
    _point(_at(DAY, 6, 20), ExtremeKind.HIGH, 180.0),
    _point(_at(DAY, 12, 20), ExtremeKind.LOW, 25.0),
    _point(_at(DAY, 18, 20), ExtremeKind.HIGH, 175.0),
)


# --- extremes_from_daily --------------------------------------------------------


def test_extremes_from_daily_merges_all_days_in_time_order(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    conditions = make_conditions()

    extremes = extremes_from_daily(conditions.daily)

    assert isinstance(extremes, tuple)
    assert len(extremes) == 4 * len(conditions.daily)
    assert [p.time for p in extremes] == sorted(p.time for p in extremes)
    first_day = extremes[:4]
    assert [(p.time, p.kind) for p in first_day] == [
        (_at(today, 0, 20), ExtremeKind.LOW),
        (_at(today, 6, 20), ExtremeKind.HIGH),
        (_at(today, 12, 20), ExtremeKind.LOW),
        (_at(today, 18, 20), ExtremeKind.HIGH),
    ]
    assert first_day[1].tide_cm == 180.0
    assert first_day[0].tide_cm == 20.0
    assert all(p.estimated is False for p in extremes)


def test_extremes_from_daily_keeps_estimated_flag(
    make_conditions: Callable[..., MarineConditions],
) -> None:
    extremes = extremes_from_daily(make_conditions(tide="fallback").daily)

    assert extremes
    assert all(p.estimated is True for p in extremes)


def test_extremes_from_daily_interleaves_unsorted_high_and_low_lists() -> None:
    daily = [
        DailyConditions(
            date=DAY,
            sunrise=None,
            sunset=None,
            moon_age_days=None,
            tide_phase=None,
            high_tides=[TideExtreme(time=_at(DAY, 9, 0), tide_cm=150.0, estimated=False)],
            low_tides=[
                TideExtreme(time=_at(DAY, 3, 0), tide_cm=30.0, estimated=False),
                TideExtreme(time=_at(DAY, 15, 0), tide_cm=40.0, estimated=False),
            ],
        )
    ]

    extremes = extremes_from_daily(daily)

    assert [(p.time.hour, p.kind) for p in extremes] == [
        (3, ExtremeKind.LOW),
        (9, ExtremeKind.HIGH),
        (15, ExtremeKind.LOW),
    ]


def test_extremes_from_daily_without_tide_data_is_empty(
    make_conditions: Callable[..., MarineConditions],
) -> None:
    assert extremes_from_daily(make_conditions(tide="none").daily) == ()
    assert extremes_from_daily([]) == ()


def test_extreme_point_is_immutable() -> None:
    point = SAMPLE[0]
    with pytest.raises(AttributeError):
        point.tide_cm = 0.0  # type: ignore[misc]


# --- classify_tide_movement -----------------------------------------------------


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        # 満潮 06:20 の前後 30 分以内（境界を含む）→ 満潮付近
        (_at(DAY, 6, 20), TideMovement.NEAR_HIGH),
        (_at(DAY, 5, 50), TideMovement.NEAR_HIGH),
        (_at(DAY, 6, 50), TideMovement.NEAR_HIGH),
        # 干潮 12:20 の前後 30 分以内 → 干潮付近
        (_at(DAY, 12, 0), TideMovement.NEAR_LOW),
        (_at(DAY, 12, 50), TideMovement.NEAR_LOW),
        # 干潮の後 → 上げ、満潮の後 → 下げ（幅のすぐ外）
        (_at(DAY, 0, 51), TideMovement.RISING),
        (_at(DAY, 3, 0), TideMovement.RISING),
        (_at(DAY, 5, 49), TideMovement.RISING),
        (_at(DAY, 6, 51), TideMovement.FALLING),
        (_at(DAY, 9, 0), TideMovement.FALLING),
        (_at(DAY, 15, 0), TideMovement.RISING),
        (_at(DAY, 21, 0), TideMovement.FALLING),
    ],
)
def test_classify_tide_movement_by_previous_extreme_and_near_window(
    at: datetime, expected: TideMovement
) -> None:
    assert classify_tide_movement(at, SAMPLE, NEAR) is expected


def test_classify_uses_next_extreme_when_none_before() -> None:
    # 最初の満干より前: 直後が満潮なら上げ、干潮なら下げ
    assert classify_tide_movement(_at(DAY, 2, 0), SAMPLE[1:], NEAR) is TideMovement.RISING
    assert classify_tide_movement(_at(DAY, 8, 0), SAMPLE[2:], NEAR) is TideMovement.FALLING


def test_classify_after_last_extreme_uses_last() -> None:
    later = _at(DAY + timedelta(days=1), 3, 0)
    assert classify_tide_movement(later, SAMPLE, NEAR) is TideMovement.FALLING


def test_classify_crosses_day_boundary_with_previous_day_extreme(
    make_conditions: Callable[..., MarineConditions], today: date
) -> None:
    # 翌日 00:00 の干潮をなくすと、翌日 00 時台は前日 18:20 の満潮の後（下げ）になる
    tomorrow = today + timedelta(days=1)
    conditions = make_conditions(
        daily_overrides={
            tomorrow: {
                "low_tides": [
                    TideExtreme(time=_at(tomorrow, 12, 20), tide_cm=25.0, estimated=False)
                ]
            }
        }
    )
    extremes = extremes_from_daily(conditions.daily)

    assert classify_tide_movement(_at(tomorrow, 1, 0), extremes, NEAR) is TideMovement.FALLING
    # 前日 23:55 は翌日 00:20 の干潮の幅内（日付をまたいで「干潮付近」）
    full = extremes_from_daily(make_conditions().daily)
    assert classify_tide_movement(_at(today, 23, 55), full, NEAR) is TideMovement.NEAR_LOW


def test_classify_near_both_picks_closer_extreme() -> None:
    extremes = (
        _point(_at(DAY, 6, 0), ExtremeKind.HIGH),
        _point(_at(DAY, 7, 0), ExtremeKind.LOW),
    )
    assert classify_tide_movement(_at(DAY, 6, 20), extremes, NEAR) is TideMovement.NEAR_HIGH
    assert classify_tide_movement(_at(DAY, 6, 40), extremes, NEAR) is TideMovement.NEAR_LOW


def test_classify_with_zero_window_only_exact_time_is_near() -> None:
    assert classify_tide_movement(_at(DAY, 6, 20), SAMPLE, 0) is TideMovement.NEAR_HIGH
    assert classify_tide_movement(_at(DAY, 6, 21), SAMPLE, 0) is TideMovement.FALLING
    assert classify_tide_movement(_at(DAY, 6, 19), SAMPLE, 0) is TideMovement.RISING


def test_classify_without_extremes_is_none() -> None:
    assert classify_tide_movement(_at(DAY, 9, 0), (), NEAR) is None


def test_classify_compares_aware_times_across_timezones() -> None:
    from datetime import UTC

    at_utc = _at(DAY, 6, 20).astimezone(UTC)
    assert classify_tide_movement(at_utc, SAMPLE, NEAR) is TideMovement.NEAR_HIGH


def test_classify_accepts_unsorted_sequence() -> None:
    shuffled: list[Any] = [SAMPLE[2], SAMPLE[0], SAMPLE[3], SAMPLE[1]]
    assert classify_tide_movement(_at(DAY, 9, 0), shuffled, NEAR) is TideMovement.FALLING
