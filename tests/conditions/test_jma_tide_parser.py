"""JmaTideParser（parsing/jma_tide.py）の単体テスト（要件 1.2, 4.4, 4.6, 8.5）。

フィクスチャ ``fixtures/jma_tide_sample.txt`` は気象庁の潮位表テキストの実データ断片で、
地点「東京」（地点記号 TK）の次の 6 行をそのまま写したもの（改変なし）:

- https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt/2025/TK.txt の末尾 3 行
  （2025-12-29〜2025-12-31）
- https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt/2026/TK.txt の先頭 3 行
  （2026-01-01〜2026-01-03）

出典：気象庁ホームページ（潮位表）を加工して作成（2026-12-09 取得）。
全行に満潮・干潮の空き枠（時刻 9999 / 潮位 999）があり、2025-12-29 は満潮が 1 回だけ、
2026-01-01〜03 は負の潮位を含み、月日は空白埋め（例: "26 1 1"）、時刻も時・分それぞれ空白埋め
（例: " 4 8" = 04:08）。形式不正のケースは、この実データ行を最小限変えた行で作る。
"""

from datetime import date, datetime
from pathlib import Path

import pytest

from app.conditions.parsing.errors import SourceFormatError
from app.conditions.parsing.jma_tide import JmaTideDay, parse_jma_tide_text
from app.core.time import JST

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "jma_tide_sample.txt"


def _fixture_text() -> str:
    return FIXTURE.read_text(encoding="ascii")


def _fixture_lines() -> list[str]:
    return [line for line in _fixture_text().splitlines() if line.strip()]


def _jst(y: int, mo: int, d: int, h: int, mi: int) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=JST)


@pytest.fixture
def days() -> dict[date, JmaTideDay]:
    return parse_jma_tide_text(_fixture_text(), "TK")


def test_fixture_is_136_column_real_data() -> None:
    lines = _fixture_lines()
    assert len(lines) == 6
    assert all(len(line) == 136 for line in lines)


def test_parses_all_days_across_year_boundary(days: dict[date, JmaTideDay]) -> None:
    assert sorted(days) == [
        date(2025, 12, 29),
        date(2025, 12, 30),
        date(2025, 12, 31),
        date(2026, 1, 1),
        date(2026, 1, 2),
        date(2026, 1, 3),
    ]
    for d, day in days.items():
        assert day.day == d
        assert day.station_code == "TK"
        assert len(day.hourly_cm) == 24


def test_hourly_values_including_negative(days: dict[date, JmaTideDay]) -> None:
    assert days[date(2025, 12, 29)].hourly_cm == (
        132, 123, 112, 101, 93, 90, 94, 106, 122, 141, 157, 165,
        163, 153, 135, 115, 94, 75, 62, 58, 65, 82, 102, 121,
    )  # fmt: skip
    # 先頭が空白の行（" 87"）を左詰めにずらさずに読む
    assert days[date(2026, 1, 1)].hourly_cm == (
        87, 119, 145, 162, 169, 166, 154, 140, 128, 123, 128, 140,
        155, 168, 175, 172, 157, 130, 94, 55, 22, 2, 0, 17,
    )  # fmt: skip
    # 負の潮位が隣接して空白なしで並ぶ（"-11-10"）
    assert days[date(2026, 1, 2)].hourly_cm == (
        48, 86, 124, 155, 175, 182, 176, 160, 142, 128, 122, 127,
        140, 158, 174, 182, 179, 160, 126, 84, 42, 7, -11, -10,
    )  # fmt: skip
    assert days[date(2026, 1, 3)].hourly_cm[-2:] == (-3, -18)


def test_high_and_low_tides_exclude_empty_slots(days: dict[date, JmaTideDay]) -> None:
    dec29 = days[date(2025, 12, 29)]
    assert dec29.highs == ((_jst(2025, 12, 29, 11, 21), 166),)
    assert dec29.lows == (
        (_jst(2025, 12, 29, 4, 54), 90),
        (_jst(2025, 12, 29, 18, 51), 58),
    )

    dec31 = days[date(2025, 12, 31)]
    assert dec31.highs == (
        (_jst(2025, 12, 31, 3, 1), 153),
        (_jst(2025, 12, 31, 13, 10), 169),
    )
    assert dec31.lows == (
        (_jst(2025, 12, 31, 7, 51), 119),
        (_jst(2025, 12, 31, 20, 43), 15),
    )

    jan1 = days[date(2026, 1, 1)]
    assert jan1.highs == (
        (_jst(2026, 1, 1, 4, 8), 169),
        (_jst(2026, 1, 1, 14, 15), 176),
    )
    assert jan1.lows == (
        (_jst(2026, 1, 1, 9, 1), 123),
        (_jst(2026, 1, 1, 21, 35), -2),
    )

    jan2 = days[date(2026, 1, 2)]
    assert jan2.highs == (
        (_jst(2026, 1, 2, 4, 58), 182),
        (_jst(2026, 1, 2, 15, 14), 183),
    )
    assert jan2.lows == (
        (_jst(2026, 1, 2, 10, 2), 122),
        (_jst(2026, 1, 2, 22, 25), -13),
    )

    jan3 = days[date(2026, 1, 3)]
    assert jan3.highs == (
        (_jst(2026, 1, 3, 5, 40), 188),
        (_jst(2026, 1, 3, 16, 5), 190),
    )
    assert jan3.lows == (
        (_jst(2026, 1, 3, 10, 53), 118),
        (_jst(2026, 1, 3, 23, 14), -19),
    )

    for day in days.values():
        for t, cm in day.highs + day.lows:
            assert cm not in (999, 9999)
            assert t.hour != 99


def test_tide_times_are_jst_aware(days: dict[date, JmaTideDay]) -> None:
    for day in days.values():
        for t, _ in day.highs + day.lows:
            assert t.tzinfo is JST
            assert t.utcoffset() is not None
            assert t.utcoffset().total_seconds() == 9 * 3600
            assert t.date() == day.day


def test_hourly_999_becomes_none() -> None:
    line = _fixture_lines()[0]
    mutated = "999" + line[3:30] + "999" + line[33:]
    result = parse_jma_tide_text(mutated, "TK")
    hourly = result[date(2025, 12, 29)].hourly_cm
    assert hourly[0] is None
    assert hourly[10] is None
    assert hourly[1] == 123


def test_crlf_and_blank_lines_are_tolerated() -> None:
    text = "\r\n".join(_fixture_lines()) + "\r\n\r\n"
    assert len(parse_jma_tide_text(text, "TK")) == 6


def test_empty_text_returns_empty_mapping() -> None:
    assert parse_jma_tide_text("", "TK") == {}


def test_short_line_is_format_error() -> None:
    line = _fixture_lines()[0]
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(line[:135], "TK")


def test_station_mismatch_is_format_error() -> None:
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(_fixture_text(), "QS")


def test_non_numeric_hourly_column_is_format_error() -> None:
    line = _fixture_lines()[0]
    mutated = line[:3] + "1X3" + line[6:]
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(mutated, "TK")


def test_non_numeric_date_is_format_error() -> None:
    line = _fixture_lines()[0]
    mutated = line[:72] + "2A" + line[74:]
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(mutated, "TK")


def test_invalid_calendar_date_is_format_error() -> None:
    line = _fixture_lines()[0]
    mutated = line[:72] + "251332" + line[78:]  # 13 月 32 日
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(mutated, "TK")


def test_non_numeric_tide_time_is_format_error() -> None:
    line = _fixture_lines()[0]
    mutated = line[:80] + "11X1" + line[84:]
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(mutated, "TK")


def test_out_of_range_tide_time_is_format_error() -> None:
    line = _fixture_lines()[0]
    mutated = line[:80] + "2561" + line[84:]  # 25:61
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text(mutated, "TK")


def test_error_in_any_line_fails_whole_text() -> None:
    lines = _fixture_lines()
    lines[4] = lines[4][:100]
    with pytest.raises(SourceFormatError):
        parse_jma_tide_text("\n".join(lines), "TK")
