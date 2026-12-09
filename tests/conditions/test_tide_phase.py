"""TidePhaseCalculator（domain/tide_phase.py）の単体テスト（要件 6.2, 6.3, 6.5）。"""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.conditions.domain.tide_phase import (
    TIDE_PHASE_BY_MOON_AGE,
    moon_age_at_jst_noon,
    previous_new_moon,
    tide_phase_for_moon_age,
)
from app.conditions.models import TidePhase
from app.core.time import JST

TOLERANCE = timedelta(minutes=10)

# 国立天文台 暦計算室「令和8年（2026）暦要表 朔弦望」の朔（JST、分単位）
# https://eco.mtk.nao.ac.jp/koyomi/yoko/2026/rekiyou263.html
NAOJ_NEW_MOONS_2026_JST = [
    datetime(2026, 1, 19, 4, 52, tzinfo=JST),
    datetime(2026, 2, 17, 21, 1, tzinfo=JST),
    datetime(2026, 3, 19, 10, 23, tzinfo=JST),
    datetime(2026, 4, 17, 20, 52, tzinfo=JST),
    datetime(2026, 5, 17, 5, 1, tzinfo=JST),
    datetime(2026, 6, 15, 11, 54, tzinfo=JST),
    datetime(2026, 7, 14, 18, 44, tzinfo=JST),
    datetime(2026, 8, 13, 2, 37, tzinfo=JST),
    datetime(2026, 9, 11, 12, 27, tzinfo=JST),
    datetime(2026, 10, 11, 0, 50, tzinfo=JST),
    datetime(2026, 11, 9, 16, 2, tzinfo=JST),
    datetime(2026, 12, 9, 9, 52, tzinfo=JST),
]

S, M, N, L, Y = (
    TidePhase.SPRING,
    TidePhase.MIDDLE,
    TidePhase.NEAP,
    TidePhase.LONG,
    TidePhase.YOUNG,
)
# design.md「潮回り対応表」を写したもの（月齢の整数部 0〜29）
EXPECTED_TABLE = {
    **dict.fromkeys((0, 1, 2), S),
    **dict.fromkeys((3, 4, 5), M),
    **dict.fromkeys((6, 7, 8), N),
    9: L,
    10: Y,
    **dict.fromkeys((11, 12), M),
    **dict.fromkeys((13, 14, 15, 16), S),
    **dict.fromkeys((17, 18, 19), M),
    **dict.fromkeys((20, 21, 22), N),
    23: L,
    24: Y,
    **dict.fromkeys((25, 26, 27), M),
    **dict.fromkeys((28, 29), S),
}


@pytest.mark.parametrize("published", NAOJ_NEW_MOONS_2026_JST, ids=lambda d: d.date().isoformat())
def test_previous_new_moon_matches_naoj_within_10_minutes(published: datetime) -> None:
    # 公表時刻の 1 時間後から遡ると、その朔が得られる
    computed = previous_new_moon((published + timedelta(hours=1)).astimezone(UTC))

    assert abs(computed - published) <= TOLERANCE
    assert computed.utcoffset() == timedelta(0)


@pytest.mark.parametrize("published", NAOJ_NEW_MOONS_2026_JST, ids=lambda d: d.date().isoformat())
def test_previous_new_moon_just_before_returns_prior_lunation(published: datetime) -> None:
    # 朔の 1 時間前から遡ると、約 29.5 日前の朔になる
    computed = previous_new_moon(published - timedelta(hours=1))

    assert timedelta(days=29.2) <= published - computed <= timedelta(days=29.9)


def test_previous_new_moon_accepts_other_timezones_and_rejects_naive() -> None:
    at = datetime(2026, 12, 20, 12, 0, tzinfo=JST)
    assert previous_new_moon(at) == previous_new_moon(at.astimezone(UTC))

    with pytest.raises(ValueError):
        previous_new_moon(datetime(2026, 12, 20, 12, 0))


def test_meeus_example_49a() -> None:
    # Meeus『Astronomical Algorithms』例 49.a: 1977-02-18 03:37:42 TD（ΔT 約 48 秒）
    computed = previous_new_moon(datetime(1977, 2, 20, tzinfo=UTC))

    assert abs(computed - datetime(1977, 2, 18, 3, 37, 42, tzinfo=UTC)) <= timedelta(minutes=2)


@pytest.mark.parametrize(
    ("day", "previous_published"),
    [
        (date(2026, 12, 9), datetime(2026, 12, 9, 9, 52, tzinfo=JST)),  # 朔の当日（約 0.09 日）
        (date(2026, 12, 8), datetime(2026, 11, 9, 16, 2, tzinfo=JST)),  # 朔の前日（約 28.8 日）
        (date(2026, 7, 1), datetime(2026, 6, 15, 11, 54, tzinfo=JST)),  # 約 16.0 日
        (date(2026, 8, 13), datetime(2026, 8, 13, 2, 37, tzinfo=JST)),  # 約 0.39 日
    ],
)
def test_moon_age_at_jst_noon_matches_published_new_moon(
    day: date, previous_published: datetime
) -> None:
    noon = datetime(day.year, day.month, day.day, 12, 0, tzinfo=JST)
    expected = (noon - previous_published) / timedelta(days=1)

    age = moon_age_at_jst_noon(day)

    assert abs(age - expected) <= TOLERANCE / timedelta(days=1)
    assert 0.0 <= age < 29.9


def test_moon_age_known_days_give_expected_phase() -> None:
    assert int(moon_age_at_jst_noon(date(2026, 12, 9))) == 0
    assert int(moon_age_at_jst_noon(date(2026, 12, 8))) == 28
    assert int(moon_age_at_jst_noon(date(2026, 7, 1))) == 16
    assert tide_phase_for_moon_age(moon_age_at_jst_noon(date(2026, 12, 9))) is S
    assert tide_phase_for_moon_age(moon_age_at_jst_noon(date(2026, 7, 1))) is S


def test_constant_table_matches_design_for_all_30_values() -> None:
    assert dict(TIDE_PHASE_BY_MOON_AGE) == EXPECTED_TABLE
    assert len(TIDE_PHASE_BY_MOON_AGE) == 30


@pytest.mark.parametrize(("integer_part", "expected"), sorted(EXPECTED_TABLE.items()))
def test_tide_phase_for_every_integer_part(integer_part: int, expected: TidePhase) -> None:
    assert tide_phase_for_moon_age(float(integer_part)) is expected
    assert tide_phase_for_moon_age(integer_part + 0.5) is expected
    assert tide_phase_for_moon_age(integer_part + 0.999) is expected


@pytest.mark.parametrize("boundary", [3, 6, 9, 10, 11, 13, 17, 20, 23, 24, 25, 28])
def test_tide_phase_boundaries(boundary: int) -> None:
    assert tide_phase_for_moon_age(boundary - 1e-9) is EXPECTED_TABLE[boundary - 1]
    assert tide_phase_for_moon_age(float(boundary)) is EXPECTED_TABLE[boundary]
    assert tide_phase_for_moon_age(boundary + 1e-9) is EXPECTED_TABLE[boundary]


def test_integer_part_above_29_is_clamped_to_29() -> None:
    assert tide_phase_for_moon_age(29.99) is S
    assert tide_phase_for_moon_age(30.2) is S


def test_negative_moon_age_is_rejected() -> None:
    with pytest.raises(ValueError):
        tide_phase_for_moon_age(-0.1)


def test_module_docstring_documents_the_table() -> None:
    import app.conditions.domain.tide_phase as module

    doc = module.__doc__ or ""
    for label in ("大潮", "中潮", "小潮", "長潮", "若潮"):
        assert label in doc
