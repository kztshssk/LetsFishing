"""SunCalculator（domain/sun.py）の単体テスト（要件 6.1, 6.4, 6.5）。"""

from datetime import date, datetime, timedelta

import pytest

import app.conditions.domain.sun as sun_module
from app.conditions.domain.sun import sun_times
from app.core.time import JST

# 国立天文台「各地のこよみ」東京（北緯 35°39'、東経 139°44'）
TOKYO_LAT = 35.65
TOKYO_LON = 139.7333
TOLERANCE = timedelta(minutes=2)


@pytest.mark.parametrize(
    ("day", "expected_rise", "expected_set"),
    [
        (date(2026, 6, 21), (4, 25), (19, 0)),  # 夏至
        (date(2026, 12, 22), (6, 47), (16, 32)),  # 冬至
    ],
)
def test_tokyo_matches_published_values(
    day: date, expected_rise: tuple[int, int], expected_set: tuple[int, int]
) -> None:
    sunrise, sunset = sun_times(TOKYO_LAT, TOKYO_LON, day)

    assert sunrise is not None and sunset is not None
    assert (
        abs(sunrise - datetime(day.year, day.month, day.day, *expected_rise, tzinfo=JST))
        <= TOLERANCE
    )
    assert (
        abs(sunset - datetime(day.year, day.month, day.day, *expected_set, tzinfo=JST)) <= TOLERANCE
    )


def test_returns_aware_asia_tokyo_on_requested_day() -> None:
    day = date(2026, 12, 9)
    sunrise, sunset = sun_times(TOKYO_LAT, TOKYO_LON, day)

    assert sunrise is not None and sunset is not None
    for value in (sunrise, sunset):
        assert value.tzinfo is not None
        assert value.utcoffset() == timedelta(hours=9)
        assert value.date() == day
    assert sunrise < sunset


def test_polar_day_returns_none() -> None:
    # 白夜（北緯 80 度の夏至）は日の出・日の入りを算出できない
    assert sun_times(80.0, 0.0, date(2026, 6, 21)) == (None, None)


def test_only_failing_value_becomes_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*args: object, **kwargs: object) -> datetime:
        raise ValueError("Sun never reaches the horizon")

    monkeypatch.setattr(sun_module, "sunset", _raise)
    sunrise, sunset = sun_times(TOKYO_LAT, TOKYO_LON, date(2026, 12, 9))

    assert sunrise is not None
    assert sunset is None
