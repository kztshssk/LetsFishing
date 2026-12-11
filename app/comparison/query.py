"""比較画面のクエリ引数の正規化と、表示する日付・列の時刻（ComparisonQuery）。

- 引数は ``date``（``YYYY-MM-DD``）、``step``（``1`` / ``3``）、``range``（``all`` / ``day``）。
  名前は URL の互換性のため変更しない（2.8）
- 未指定は既定値（翌日・3 時間・日中）で、無効扱いにしない（2.2）。範囲外の日付・形式不正・
  未知の値は既定値に置き換え、``invalid_fields`` に記録する（2.9）
- 比較できる日付は今日（Asia/Tokyo）から 3 日後までの 4 日（2.1）
- 列の時刻は表示範囲の開始時刻から表示間隔ごと（2.3〜2.5）。日中の範囲は設定で決まる（2.6）

I/O を持たない純粋モジュール。「今日」は注入された現在時刻から ``today_in_jst`` で求める。
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final, Literal
from urllib.parse import urlencode

from app.comparison.config import DisplayConfig
from app.core.time import JST, ensure_aware

RangeKey = Literal["all", "day"]  # 終日 / 日中
StepHours = Literal[1, 3]
QueryField = Literal["date", "step", "range"]

DEFAULT_STEP: Final[StepHours] = 3
DEFAULT_RANGE: Final[RangeKey] = "day"

# 比較できる日付: 今日〜今日から 3 日後（上流の条件データの受け付け期間と同じ）
MAX_DAYS_AHEAD: Final[int] = 3

_STEPS: Final[Mapping[str, StepHours]] = {"1": 1, "3": 3}
_RANGES: Final[Mapping[str, RangeKey]] = {"all": "all", "day": "day"}
_DATE_PATTERN: Final[re.Pattern[str]] = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_WEEKDAYS_JA: Final[tuple[str, ...]] = ("月", "火", "水", "木", "金", "土", "日")


@dataclass(frozen=True)
class ComparisonQuery:
    """正規化済みの表示条件。"""

    date: date
    step: StepHours
    range: RangeKey


@dataclass(frozen=True)
class ParsedQuery:
    """クエリの解釈結果。``invalid_fields`` は既定値に置き換えた項目（date, step, range の順）。"""

    query: ComparisonQuery
    invalid_fields: tuple[QueryField, ...]


@dataclass(frozen=True)
class DateOption:
    """日付タブの 1 件。"""

    date: date
    label: str  # "12/9（水）"
    relative_label: str  # "今日" / "明日" / "2日後" / "3日後"


def today_in_jst(now: datetime) -> date:
    """注入された aware な現在時刻から、Asia/Tokyo の今日を求める。"""
    return ensure_aware(now).astimezone(JST).date()


def date_label_ja(day: date) -> str:
    """月日と曜日の表示（例: "12/9（水）"）。日付タブと詳細の時刻で共通に使う。"""
    return f"{day.month}/{day.day}（{_WEEKDAYS_JA[day.weekday()]}）"


def _relative_label(days_ahead: int) -> str:
    if days_ahead == 0:
        return "今日"
    if days_ahead == 1:
        return "明日"
    return f"{days_ahead}日後"


def date_options(today: date) -> tuple[DateOption, ...]:
    """今日から 3 日後までの 4 件の日付の選択肢（2.1）。"""
    options: list[DateOption] = []
    for days_ahead in range(MAX_DAYS_AHEAD + 1):
        day = today + timedelta(days=days_ahead)
        options.append(
            DateOption(
                date=day,
                label=date_label_ja(day),
                relative_label=_relative_label(days_ahead),
            )
        )
    return tuple(options)


def _parse_date(raw: str, today: date) -> date | None:
    if _DATE_PATTERN.fullmatch(raw) is None:
        return None
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        return None
    if not today <= value <= today + timedelta(days=MAX_DAYS_AHEAD):
        return None
    return value


def parse_comparison_query(raw: Mapping[str, str], today: date) -> ParsedQuery:
    """クエリ引数を解釈し、不正な項目を既定値に置き換える（2.2, 2.4, 2.5, 2.8, 2.9）。"""
    invalid: list[QueryField] = []

    selected_date = today + timedelta(days=1)
    if "date" in raw:
        parsed_date = _parse_date(raw["date"], today)
        if parsed_date is None:
            invalid.append("date")
        else:
            selected_date = parsed_date

    step: StepHours = DEFAULT_STEP
    if "step" in raw:
        parsed_step = _STEPS.get(raw["step"])
        if parsed_step is None:
            invalid.append("step")
        else:
            step = parsed_step

    range_key: RangeKey = DEFAULT_RANGE
    if "range" in raw:
        parsed_range = _RANGES.get(raw["range"])
        if parsed_range is None:
            invalid.append("range")
        else:
            range_key = parsed_range

    return ParsedQuery(
        query=ComparisonQuery(date=selected_date, step=step, range=range_key),
        invalid_fields=tuple(invalid),
    )


def column_hours(query: ComparisonQuery, display: DisplayConfig) -> tuple[int, ...]:
    """列の時刻。終日は 0〜23、日中は設定の開始〜終了（両端を含む）を開始から step 刻み。"""
    if query.range == "all":
        start, end = 0, 23
    else:
        start, end = display.daytime_start_hour, display.daytime_end_hour
    return tuple(range(start, end + 1, query.step))


def to_query_string(query: ComparisonQuery) -> str:
    """選択内容を URL のクエリ文字列に戻す（例: ``date=2026-12-09&step=3&range=day``）。"""
    return urlencode({"date": query.date.isoformat(), "step": query.step, "range": query.range})
