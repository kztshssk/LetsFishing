"""気象庁潮位表テキストの固定長パーサー（JmaTideParser）。

潮位表テキストは 1 行 = 1 日、136 文字の固定長。列位置（1 始まり）:

- 1〜72: 0〜23 時の毎時潮位（3 文字×24、cm、負値あり、右詰め空白埋め）
- 73〜78: 年月日 YYMMDD（各 2 文字、空白埋め。年は 2000＋YY）
- 79〜80: 地点記号（2 文字）
- 81〜108: 満潮 4 組（時刻 HHMM 4 文字＋潮位 3 文字。時・分は各 2 文字の空白埋め）
- 109〜136: 干潮 4 組（同形式）

空き枠は時刻 ``9999`` / 潮位 ``999``。負の潮位は空白なしで隣接しうる（例: ``-11-10``）ため、
空白区切りでは分割せず列位置で切り出す。潮位は潮位表基準面からの cm。
"""

from dataclasses import dataclass
from datetime import date, datetime

from app.conditions.parsing.errors import SourceFormatError
from app.core.time import JST

LINE_LENGTH = 136
_HOURLY_WIDTH = 3
_HOURS = 24
_DATE_START = 72
_STATION_START = 78
_HIGHS_START = 80
_LOWS_START = 108
_SLOT_WIDTH = 7  # HHMM 4 文字 + 潮位 3 文字
_SLOTS = 4

_MISSING_TIME = "9999"
_MISSING_CM = 999


@dataclass(frozen=True)
class JmaTideDay:
    """潮位表 1 日分。``hourly_cm`` は 0〜23 時（欠損は None）、満干は空き枠を除いた最大 4 件。"""

    day: date
    station_code: str
    hourly_cm: tuple[int | None, ...]  # 長さ 24（0〜23 時）
    highs: tuple[tuple[datetime, int], ...]  # 空き枠を除いた最大 4 件、Asia/Tokyo aware
    lows: tuple[tuple[datetime, int], ...]


def parse_jma_tide_text(text: str, expected_station: str) -> dict[date, JmaTideDay]:
    """潮位表テキスト全体をパースし、日付 → ``JmaTideDay`` を返す。

    空行は無視する。行末の改行・空白を除いて 136 文字未満の行、地点記号の不一致、
    数値化できない列、実在しない日付・時刻があれば ``SourceFormatError``（全体を不正とする）。
    """
    result: dict[date, JmaTideDay] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if not line:
            continue
        day = _parse_line(line, expected_station, lineno)
        result[day.day] = day
    return result


def _parse_line(line: str, expected_station: str, lineno: int) -> JmaTideDay:
    if len(line) < LINE_LENGTH:
        raise SourceFormatError(f"line {lineno}: expected {LINE_LENGTH} chars, got {len(line)}")

    station = line[_STATION_START : _STATION_START + 2]
    if station != expected_station:
        raise SourceFormatError(
            f"line {lineno}: station code {station!r} does not match {expected_station!r}"
        )

    hourly: list[int | None] = []
    for h in range(_HOURS):
        start = h * _HOURLY_WIDTH
        cm = _to_int(line[start : start + _HOURLY_WIDTH], lineno, f"hour {h}")
        hourly.append(None if cm == _MISSING_CM else cm)

    yy = _to_int(line[_DATE_START : _DATE_START + 2], lineno, "year")
    mm = _to_int(line[_DATE_START + 2 : _DATE_START + 4], lineno, "month")
    dd = _to_int(line[_DATE_START + 4 : _DATE_START + 6], lineno, "day")
    try:
        day = date(2000 + yy, mm, dd)
    except ValueError as exc:
        raise SourceFormatError(f"line {lineno}: invalid date {yy}/{mm}/{dd}") from exc

    return JmaTideDay(
        day=day,
        station_code=station,
        hourly_cm=tuple(hourly),
        highs=_parse_slots(line, _HIGHS_START, day, lineno, "high"),
        lows=_parse_slots(line, _LOWS_START, day, lineno, "low"),
    )


def _parse_slots(
    line: str, start: int, day: date, lineno: int, kind: str
) -> tuple[tuple[datetime, int], ...]:
    slots: list[tuple[datetime, int]] = []
    for i in range(_SLOTS):
        offset = start + i * _SLOT_WIDTH
        time_field = line[offset : offset + 4]
        cm = _to_int(line[offset + 4 : offset + _SLOT_WIDTH], lineno, f"{kind} {i + 1} height")
        if time_field == _MISSING_TIME or cm == _MISSING_CM:
            continue
        hh = _to_int(time_field[:2], lineno, f"{kind} {i + 1} hour")
        mi = _to_int(time_field[2:], lineno, f"{kind} {i + 1} minute")
        try:
            at = datetime(day.year, day.month, day.day, hh, mi, tzinfo=JST)
        except ValueError as exc:
            raise SourceFormatError(
                f"line {lineno}: invalid {kind} {i + 1} time {time_field!r}"
            ) from exc
        slots.append((at, cm))
    return tuple(slots)


def _to_int(field: str, lineno: int, name: str) -> int:
    try:
        return int(field.strip())
    except ValueError as exc:
        raise SourceFormatError(f"line {lineno}: {name} is not numeric: {field!r}") from exc
