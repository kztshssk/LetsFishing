package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TideEvent;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.jspecify.annotations.Nullable;

/**
 * 気象庁の潮位表（1 行 136 文字・1 行 1 日の固定長テキスト）を解析する。
 *
 * <p>値は空白で分割せず、列の位置で切り出す（負の値が隣とつながることがあるため）。列の位置（0 始まり、終わりを含まない）は次のとおり。
 *
 * <ul>
 *   <li>{@code [0,72)}: 0〜23 時の毎時潮位（cm）。3 文字 × 24
 *   <li>{@code [72,78)}: 年月日（YYMMDD、各 2 文字で空白埋め）
 *   <li>{@code [78,80)}: 地点記号
 *   <li>{@code [80,108)}: 満潮 4 組。1 組は時刻（HHMM、時・分が各 2 文字で空白埋め）4 文字 ＋ 潮位 3 文字
 *   <li>{@code [108,136)}: 干潮 4 組。形は満潮と同じ
 * </ul>
 *
 * <p>満干の時刻が {@code 9999} か潮位が {@code 999} の組は空き枠として除く（要件 4.6）。毎時潮位の {@code 999} は値なしにし、その日を不完全とする。
 */
public final class TideTableParser {

    private static final int LINE_LENGTH = 136;

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    private static final int HOURS = 24;
    private static final int HOURLY_WIDTH = 3;
    private static final int DATE_START = 72;
    private static final int STATION_START = 78;
    private static final int HIGH_TIDES_START = 80;
    private static final int LOW_TIDES_START = 108;
    private static final int EVENTS_PER_KIND = 4;
    private static final int EVENT_WIDTH = 7;

    private static final String EMPTY_TIME = "9999";
    private static final String EMPTY_LEVEL = "999";

    private TideTableParser() {}

    /**
     * 1 地点・1 年分の潮位表を解析する。
     *
     * @param text 潮位表のテキスト（改行区切り。末尾の改行はあってもなくてもよい）
     * @param stationCode 期待する地点記号
     * @return 日ごとの毎時潮位と満干
     * @throws IllegalArgumentException 形式の誤り（行が 136 文字でない、数値でない、存在しない日付・時刻、地点記号や年の違い、同じ日の重複、行がない）
     */
    public static TideTableYear parse(String text, String stationCode) {
        List<String> lines = text.lines().toList();
        if (lines.isEmpty()) {
            throw new IllegalArgumentException("tide table has no lines");
        }
        Map<LocalDate, TideTableYear.Day> days = new TreeMap<>();
        Integer year = null;
        for (int i = 0; i < lines.size(); i++) {
            int lineNumber = i + 1;
            TideTableYear.Day day = parseLine(lines.get(i), stationCode, lineNumber);
            int lineYear = day.date().getYear();
            if (year == null) {
                year = lineYear;
            } else if (year != lineYear) {
                throw malformed(lineNumber, "year " + lineYear + " differs from " + year);
            }
            if (days.put(day.date(), day) != null) {
                throw malformed(lineNumber, "duplicate date " + day.date());
            }
        }
        return new TideTableYear(stationCode, year, days);
    }

    private static TideTableYear.Day parseLine(String line, String stationCode, int lineNumber) {
        if (line.length() != LINE_LENGTH) {
            throw malformed(lineNumber, "line must be " + LINE_LENGTH + " characters: " + line.length());
        }
        String station = line.substring(STATION_START, STATION_START + 2);
        if (!station.equals(stationCode)) {
            throw malformed(lineNumber, "station code " + station + " differs from " + stationCode);
        }
        LocalDate date = parseDate(line, lineNumber);

        List<@Nullable Integer> tideCm = new ArrayList<>(HOURS);
        for (int hour = 0; hour < HOURS; hour++) {
            int start = hour * HOURLY_WIDTH;
            String field = line.substring(start, start + HOURLY_WIDTH);
            tideCm.add(field.equals(EMPTY_LEVEL) ? null : parseInt(field, lineNumber, "hourly tide"));
        }
        List<TideEvent> highTides = parseEvents(line, HIGH_TIDES_START, date, lineNumber);
        List<TideEvent> lowTides = parseEvents(line, LOW_TIDES_START, date, lineNumber);
        return new TideTableYear.Day(date, tideCm, highTides, lowTides);
    }

    private static LocalDate parseDate(String line, int lineNumber) {
        int yy = parseInt(line.substring(DATE_START, DATE_START + 2), lineNumber, "year");
        int month = parseInt(line.substring(DATE_START + 2, DATE_START + 4), lineNumber, "month");
        int dayOfMonth = parseInt(line.substring(DATE_START + 4, DATE_START + 6), lineNumber, "day");
        try {
            return LocalDate.of(2000 + yy, month, dayOfMonth);
        } catch (DateTimeException e) {
            throw malformed(lineNumber, "invalid date: " + line.substring(DATE_START, STATION_START), e);
        }
    }

    private static List<TideEvent> parseEvents(String line, int start, LocalDate date, int lineNumber) {
        List<TideEvent> events = new ArrayList<>(EVENTS_PER_KIND);
        for (int i = 0; i < EVENTS_PER_KIND; i++) {
            int offset = start + i * EVENT_WIDTH;
            String time = line.substring(offset, offset + 4);
            String level = line.substring(offset + 4, offset + EVENT_WIDTH);
            if (time.equals(EMPTY_TIME) || level.equals(EMPTY_LEVEL)) {
                continue;
            }
            int hour = parseInt(time.substring(0, 2), lineNumber, "tide event hour");
            int minute = parseInt(time.substring(2, 4), lineNumber, "tide event minute");
            int tideCm = parseInt(level, lineNumber, "tide event level");
            LocalTime localTime;
            try {
                localTime = LocalTime.of(hour, minute);
            } catch (DateTimeException e) {
                throw malformed(lineNumber, "invalid tide event time: " + time, e);
            }
            events.add(new TideEvent(date.atTime(localTime).atZone(TOKYO), tideCm));
        }
        return events;
    }

    private static int parseInt(String field, int lineNumber, String name) {
        try {
            return Integer.parseInt(field.strip());
        } catch (NumberFormatException e) {
            throw malformed(lineNumber, name + " is not a number: '" + field + "'", e);
        }
    }

    private static IllegalArgumentException malformed(int lineNumber, String message) {
        return new IllegalArgumentException("malformed tide table at line " + lineNumber + ": " + message);
    }

    private static IllegalArgumentException malformed(int lineNumber, String message, Exception cause) {
        return new IllegalArgumentException("malformed tide table at line " + lineNumber + ": " + message, cause);
    }
}
