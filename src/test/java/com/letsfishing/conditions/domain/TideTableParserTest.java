package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.TideEvent;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Arrays;
import java.util.Objects;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class TideTableParserTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    // 満潮または干潮の 4 組がすべて空き枠（28 文字）
    private static final String EMPTY_EVENTS = "9999999".repeat(4);

    private static String fixture() throws IOException {
        try (InputStream in =
                TideTableParserTest.class.getClassLoader().getResourceAsStream("conditions/jma-tide-MR-2026.txt")) {
            return new String(Objects.requireNonNull(in).readAllBytes(), StandardCharsets.US_ASCII);
        }
    }

    private static String hourly(int... values) {
        StringBuilder sb = new StringBuilder();
        for (int value : values) {
            sb.append(String.format("%3d", value));
        }
        return sb.toString();
    }

    private static String flatHourly(int value) {
        int[] values = new int[24];
        Arrays.fill(values, value);
        return hourly(values);
    }

    /** 1 行（136 文字）を組み立てる。 */
    private static String line(String hourly, String date, String station, String highs, String lows) {
        return hourly + date + station + highs + lows;
    }

    private static String emptyDay(String date) {
        return line(flatHourly(50), date, "MR", EMPTY_EVENTS, EMPTY_EVENTS);
    }

    private static ZonedDateTime at(int month, int day, int hour, int minute) {
        return ZonedDateTime.of(2026, month, day, hour, minute, 0, 0, TOKYO);
    }

    private static TideTableYear.Day day(TideTableYear year, LocalDate date) {
        return year.day(date).orElseThrow();
    }

    @Test
    void 実データの見本を日ごとの毎時潮位と満干にする() throws IOException {
        TideTableYear year = TideTableParser.parse(fixture(), "MR");

        assertThat(year.stationCode()).isEqualTo("MR");
        assertThat(year.year()).isEqualTo(2026);
        assertThat(year.days().keySet())
                .containsExactly(
                        LocalDate.of(2026, 12, 13),
                        LocalDate.of(2026, 12, 14),
                        LocalDate.of(2026, 12, 15),
                        LocalDate.of(2026, 12, 16),
                        LocalDate.of(2026, 12, 17),
                        LocalDate.of(2026, 12, 18),
                        LocalDate.of(2026, 12, 19));
        assertThat(year.days().values()).allMatch(TideTableYear.Day::isComplete);

        TideTableYear.Day first = day(year, LocalDate.of(2026, 12, 13));
        assertThat(first.date()).isEqualTo(LocalDate.of(2026, 12, 13));
        assertThat(first.tideCm())
                .containsExactly(
                        10, 10, 22, 43, 68, 94, 115, 127, 130, 124, 113, 100, 92, 91, 97, 109, 122, 133, 136, 129, 112,
                        89, 63, 39);
        assertThat(first.highTides())
                .containsExactly(new TideEvent(at(12, 13, 7, 46), 130), new TideEvent(at(12, 13, 17, 49), 136));
        assertThat(first.lowTides())
                .containsExactly(new TideEvent(at(12, 13, 0, 31), 8), new TideEvent(at(12, 13, 12, 41), 90));
    }

    @Test
    void 時刻が23時台の満潮と空白埋めの潮位を読む() throws IOException {
        TideTableYear year = TideTableParser.parse(fixture(), "MR");

        TideTableYear.Day day = day(year, LocalDate.of(2026, 12, 18));
        assertThat(day.tideCm()).startsWith(88, 79, 69).endsWith(83, 92, 97);
        assertThat(day.highTides())
                .containsExactly(new TideEvent(at(12, 18, 10, 54), 127), new TideEvent(at(12, 18, 23, 48), 99));
        assertThat(day.lowTides())
                .containsExactly(new TideEvent(at(12, 18, 3, 53), 60), new TideEvent(at(12, 18, 17, 53), 62));
    }

    @Test
    void 空き枠は満干に含めない() throws IOException {
        TideTableYear year = TideTableParser.parse(fixture(), "MR");

        TideTableYear.Day last = day(year, LocalDate.of(2026, 12, 19));
        assertThat(last.highTides()).containsExactly(new TideEvent(at(12, 19, 11, 37), 129));
        assertThat(last.lowTides())
                .containsExactly(new TideEvent(at(12, 19, 5, 0), 74), new TideEvent(at(12, 19, 18, 55), 45));

        assertThat(year.days().values()).allSatisfy(d -> {
            assertThat(d.highTides()).hasSizeBetween(1, 2);
            assertThat(d.lowTides()).hasSize(2);
            assertThat(d.highTides()).noneMatch(e -> e.tideCm() == 999);
            assertThat(d.lowTides()).noneMatch(e -> e.tideCm() == 999);
            assertThat(d.highTides()).allMatch(e -> e.time().toLocalDate().equals(d.date()));
            assertThat(d.lowTides()).allMatch(e -> e.time().toLocalDate().equals(d.date()));
        });
    }

    @Test
    void 隣とつながった負の値を列の位置で切り出す() {
        String text = line(
                hourly(-17, -10, -5, 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100),
                "26 1 1",
                "MR",
                "1230100" + "9999999".repeat(3),
                " 0 0-17" + "2359-20" + "9999999".repeat(2));

        TideTableYear year = TideTableParser.parse(text + "\n", "MR");

        TideTableYear.Day day = day(year, LocalDate.of(2026, 1, 1));
        assertThat(day.tideCm()).startsWith(-17, -10, -5, 0);
        assertThat(day.highTides()).containsExactly(new TideEvent(at(1, 1, 12, 30), 100));
        assertThat(day.lowTides())
                .containsExactly(new TideEvent(at(1, 1, 0, 0), -17), new TideEvent(at(1, 1, 23, 59), -20));
    }

    @Test
    void 満干の4組をすべて読む() {
        String text = line(
                flatHourly(50),
                "26 2 3",
                "MR",
                " 1 0101" + " 7 0102" + "13 0103" + "19 0104",
                " 4 0 10" + "10 0 20" + "16 0 30" + "22 0 40");

        TideTableYear.Day day = day(TideTableParser.parse(text, "MR"), LocalDate.of(2026, 2, 3));

        assertThat(day.highTides()).extracting(TideEvent::tideCm).containsExactly(101.0, 102.0, 103.0, 104.0);
        assertThat(day.lowTides()).extracting(TideEvent::tideCm).containsExactly(10.0, 20.0, 30.0, 40.0);
        assertThat(day.lowTides()).extracting(e -> e.time().getHour()).containsExactly(4, 10, 16, 22);
    }

    @Test
    void 時刻か潮位の一方だけが空き枠の組も除く() {
        String text =
                line(flatHourly(50), "26 3 4", "MR", "9999120" + " 5 0999" + EMPTY_EVENTS.substring(14), EMPTY_EVENTS);

        TideTableYear.Day day = day(TideTableParser.parse(text, "MR"), LocalDate.of(2026, 3, 4));

        assertThat(day.highTides()).isEmpty();
        assertThat(day.lowTides()).isEmpty();
    }

    @Test
    void 毎時潮位に999がある日は不完全とし番兵値を持たない() {
        int[] values = new int[24];
        Arrays.fill(values, 50);
        values[5] = 999;
        String text = line(hourly(values), "26 4 5", "MR", EMPTY_EVENTS, EMPTY_EVENTS);

        TideTableYear.Day day = day(TideTableParser.parse(text, "MR"), LocalDate.of(2026, 4, 5));

        assertThat(day.isComplete()).isFalse();
        assertThat(day.tideCm()).hasSize(24);
        assertThat(day.tideCm().get(5)).isNull();
        assertThat(day.tideCm()).doesNotContain(999);
    }

    @Test
    void 掲載のない日は値なし() throws IOException {
        TideTableYear year = TideTableParser.parse(fixture(), "MR");

        assertThat(year.day(LocalDate.of(2026, 12, 20))).isEmpty();
    }

    @ParameterizedTest
    @ValueSource(ints = {135, 137})
    void 行が136文字でなければ形式の誤り(int length) {
        String valid = emptyDay("26 4 5");
        String text = length < 136 ? valid.substring(0, length) : valid + " ";

        assertThatThrownBy(() -> TideTableParser.parse(text, "MR")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 地点記号が違えば形式の誤り() {
        assertThatThrownBy(() -> TideTableParser.parse(emptyDay("26 4 5"), "TK"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("TK");
    }

    @ParameterizedTest
    @ValueSource(strings = {" 5x", "   ", "+-1"})
    void 毎時潮位が数値でなければ形式の誤り(String value) {
        String text = line(value + flatHourly(50).substring(3), "26 4 5", "MR", EMPTY_EVENTS, EMPTY_EVENTS);

        assertThatThrownBy(() -> TideTableParser.parse(text, "MR")).isInstanceOf(IllegalArgumentException.class);
    }

    @ParameterizedTest
    @ValueSource(strings = {"2613 1", "26 230", "26 0 1", "2a 4 5"})
    void 存在しない日付は形式の誤り(String date) {
        assertThatThrownBy(() -> TideTableParser.parse(emptyDay(date), "MR"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @ParameterizedTest
    @ValueSource(strings = {"2400100", "1260100", "1 3x100", "1230x00"})
    void 存在しない満干の時刻や数値でない潮位は形式の誤り(String event) {
        String text = line(flatHourly(50), "26 4 5", "MR", event + EMPTY_EVENTS.substring(7), EMPTY_EVENTS);

        assertThatThrownBy(() -> TideTableParser.parse(text, "MR")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 年の違う行や同じ日の行が混ざれば形式の誤り() {
        String day1 = emptyDay("26 4 5");
        String otherYear = emptyDay("27 4 6");

        assertThatThrownBy(() -> TideTableParser.parse(day1 + "\n" + otherYear + "\n", "MR"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> TideTableParser.parse(day1 + "\n" + day1 + "\n", "MR"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 空のテキストや空行は形式の誤り() {
        String day1 = emptyDay("26 4 5");

        assertThatThrownBy(() -> TideTableParser.parse("", "MR")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> TideTableParser.parse(day1 + "\n\n" + emptyDay("26 4 6"), "MR"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 解析結果は変更できない() throws IOException {
        TideTableYear year = TideTableParser.parse(fixture(), "MR");
        TideTableYear.Day day = day(year, LocalDate.of(2026, 12, 13));

        assertThatThrownBy(() -> year.days().clear()).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(() -> day.tideCm().set(0, 1)).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(() -> day.highTides().clear()).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(() -> day.lowTides().clear()).isInstanceOf(UnsupportedOperationException.class);
    }
}
