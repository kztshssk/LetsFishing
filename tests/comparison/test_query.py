"""ComparisonQuery（クエリの正規化・日付の選択肢・列の時刻）の単体テスト（2.1〜2.5, 2.8, 2.9）。"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.comparison.config import DisplayConfig
from app.comparison.query import (
    DEFAULT_RANGE,
    DEFAULT_STEP,
    ComparisonQuery,
    DateOption,
    ParsedQuery,
    column_hours,
    date_options,
    parse_comparison_query,
    to_query_string,
    today_in_jst,
)
from app.core.time import JST

TODAY = date(2026, 12, 9)  # 固定時計（2026-12-09 09:00 JST）の今日。水曜日


def _display(start: int = 4, end: int = 19) -> DisplayConfig:
    return DisplayConfig(
        max_spots=20,
        daytime_start_hour=start,
        daytime_end_hour=end,
        good_min_score=70,
        fair_min_score=40,
        near_extreme_minutes=30,
    )


# --- 今日 -------------------------------------------------------------------------


def test_today_in_jst_uses_fixed_clock(fixed_clock: Any) -> None:
    assert today_in_jst(fixed_clock()) == TODAY


def test_today_in_jst_converts_other_timezones_to_tokyo() -> None:
    # UTC 2026-12-09 15:30 は JST 2026-12-10 00:30
    assert today_in_jst(datetime(2026, 12, 9, 15, 30, tzinfo=UTC)) == date(2026, 12, 10)
    assert today_in_jst(datetime(2026, 12, 9, 23, 59, tzinfo=JST)) == TODAY


def test_today_in_jst_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        today_in_jst(datetime(2026, 12, 9, 9, 0))


# --- 日付の選択肢（2.1） -----------------------------------------------------------


def test_date_options_are_today_to_three_days_ahead() -> None:
    options = date_options(TODAY)

    assert options == (
        DateOption(date=date(2026, 12, 9), label="12/9（水）", relative_label="今日"),
        DateOption(date=date(2026, 12, 10), label="12/10（木）", relative_label="明日"),
        DateOption(date=date(2026, 12, 11), label="12/11（金）", relative_label="2日後"),
        DateOption(date=date(2026, 12, 12), label="12/12（土）", relative_label="3日後"),
    )


def test_date_options_cross_month_and_year() -> None:
    options = date_options(date(2026, 12, 30))

    assert [o.label for o in options] == [
        "12/30（水）",
        "12/31（木）",
        "1/1（金）",
        "1/2（土）",
    ]
    assert options[-1].date == date(2027, 1, 2)


def test_date_options_weekday_labels_cover_whole_week() -> None:
    labels = [date_options(TODAY + timedelta(days=n))[0].label[-2] for n in range(7)]
    assert labels == ["水", "木", "金", "土", "日", "月", "火"]


# --- クエリの解釈（2.2, 2.4, 2.5, 2.8, 2.9） ---------------------------------------


def test_defaults_when_unspecified() -> None:
    parsed = parse_comparison_query({}, TODAY)

    assert parsed == ParsedQuery(
        query=ComparisonQuery(date=date(2026, 12, 10), step=3, range="day"),
        invalid_fields=(),
    )
    assert DEFAULT_STEP == 3
    assert DEFAULT_RANGE == "day"


@pytest.mark.parametrize(
    ("raw_date", "expected"),
    [
        ("2026-12-09", date(2026, 12, 9)),  # 今日
        ("2026-12-10", date(2026, 12, 10)),
        ("2026-12-12", date(2026, 12, 12)),  # 3 日後
    ],
)
def test_dates_within_window_are_accepted(raw_date: str, expected: date) -> None:
    parsed = parse_comparison_query({"date": raw_date}, TODAY)

    assert parsed.query.date == expected
    assert parsed.invalid_fields == ()


@pytest.mark.parametrize(
    "raw_date",
    [
        "2026-12-08",  # 昨日
        "2026-12-13",  # 4 日後
        "2026-13-01",  # 存在しない月
        "2026-02-30",  # 存在しない日
        "20261209",  # 形式不正
        "2026-12-9",  # 0 埋めなし
        " 2026-12-09",
        "",
        "tomorrow",
    ],
)
def test_invalid_or_out_of_range_dates_fall_back_to_tomorrow(raw_date: str) -> None:
    parsed = parse_comparison_query({"date": raw_date}, TODAY)

    assert parsed.query.date == date(2026, 12, 10)
    assert parsed.invalid_fields == ("date",)


@pytest.mark.parametrize(("raw", "expected"), [("1", 1), ("3", 3)])
def test_valid_steps(raw: str, expected: int) -> None:
    parsed = parse_comparison_query({"step": raw}, TODAY)

    assert parsed.query.step == expected
    assert parsed.invalid_fields == ()


@pytest.mark.parametrize("raw", ["2", "0", "6", "-1", "03", "1.0", "", "abc", "３"])
def test_invalid_steps_fall_back_to_default(raw: str) -> None:
    parsed = parse_comparison_query({"step": raw}, TODAY)

    assert parsed.query.step == 3
    assert parsed.invalid_fields == ("step",)


@pytest.mark.parametrize("raw", ["all", "day"])
def test_valid_ranges(raw: str) -> None:
    parsed = parse_comparison_query({"range": raw}, TODAY)

    assert parsed.query.range == raw
    assert parsed.invalid_fields == ()


@pytest.mark.parametrize("raw", ["night", "ALL", "Day", ""])
def test_invalid_ranges_fall_back_to_default(raw: str) -> None:
    parsed = parse_comparison_query({"range": raw}, TODAY)

    assert parsed.query.range == "day"
    assert parsed.invalid_fields == ("range",)


def test_all_fields_specified_are_restored() -> None:
    parsed = parse_comparison_query({"date": "2026-12-12", "step": "1", "range": "all"}, TODAY)

    assert parsed == ParsedQuery(
        query=ComparisonQuery(date=date(2026, 12, 12), step=1, range="all"),
        invalid_fields=(),
    )


def test_all_invalid_fields_are_recorded_in_fixed_order() -> None:
    parsed = parse_comparison_query({"range": "night", "step": "2", "date": "2026-12-13"}, TODAY)

    assert parsed == ParsedQuery(
        query=ComparisonQuery(date=date(2026, 12, 10), step=3, range="day"),
        invalid_fields=("date", "step", "range"),
    )


def test_unknown_query_keys_are_ignored() -> None:
    parsed = parse_comparison_query({"sort": "tide", "date": "2026-12-11"}, TODAY)

    assert parsed.query.date == date(2026, 12, 11)
    assert parsed.invalid_fields == ()


def test_only_invalid_field_is_replaced() -> None:
    parsed = parse_comparison_query({"date": "2026-12-11", "step": "1", "range": "night"}, TODAY)

    assert parsed.query == ComparisonQuery(date=date(2026, 12, 11), step=1, range="day")
    assert parsed.invalid_fields == ("range",)


def test_query_is_immutable() -> None:
    query = ComparisonQuery(date=TODAY, step=3, range="day")
    with pytest.raises(AttributeError):
        query.step = 1  # type: ignore[misc]


# --- 列の時刻（2.3〜2.6） ----------------------------------------------------------


def test_column_hours_all_day_hourly() -> None:
    query = ComparisonQuery(date=TODAY, step=1, range="all")
    assert column_hours(query, _display()) == tuple(range(24))


def test_column_hours_all_day_every_three_hours() -> None:
    query = ComparisonQuery(date=TODAY, step=3, range="all")
    assert column_hours(query, _display()) == (0, 3, 6, 9, 12, 15, 18, 21)


def test_column_hours_daytime_hourly_includes_both_ends() -> None:
    query = ComparisonQuery(date=TODAY, step=1, range="day")
    assert column_hours(query, _display()) == tuple(range(4, 20))


def test_column_hours_daytime_every_three_hours() -> None:
    query = ComparisonQuery(date=TODAY, step=3, range="day")
    assert column_hours(query, _display()) == (4, 7, 10, 13, 16, 19)


def test_column_hours_follow_configured_daytime() -> None:
    query = ComparisonQuery(date=TODAY, step=3, range="day")
    assert column_hours(query, _display(start=6, end=17)) == (6, 9, 12, 15)


# --- URL への復元（2.8） -----------------------------------------------------------


def test_to_query_string() -> None:
    query = ComparisonQuery(date=TODAY, step=3, range="day")
    assert to_query_string(query) == "date=2026-12-09&step=3&range=day"


def test_query_string_round_trips() -> None:
    query = ComparisonQuery(date=date(2026, 12, 11), step=1, range="all")
    raw = dict(pair.split("=") for pair in to_query_string(query).split("&"))

    assert parse_comparison_query(raw, TODAY) == ParsedQuery(query=query, invalid_fields=())
