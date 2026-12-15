package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import com.letsfishing.core.Coordinates;
import java.time.Duration;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class SunMoonCalculatorTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    // 国立天文台 暦計算室「各地のこよみ」の東京の地点（緯度 35.6581°、経度 139.7414°、標高 0 m）
    private static final Coordinates TOKYO_NAOJ = new Coordinates(35.6581, 139.7414);

    private static final Duration TOLERANCE = Duration.ofMinutes(2);

    /**
     * 東京の日の出・日の入り（日本標準時、分単位）。出典: 国立天文台 暦計算室「日の出入り（東京）」
     * https://eco.mtk.nao.ac.jp/koyomi/dni/2026/s1312.html （2026 年 12 月）、
     * https://eco.mtk.nao.ac.jp/koyomi/dni/2026/s1306.html （2026 年 6 月）。2026-12-15 に確認した。
     */
    @ParameterizedTest
    @CsvSource({
        "2026-12-01, 06:32, 16:28",
        "2026-12-15, 06:43, 16:29",
        "2026-12-21, 06:46, 16:31",
        "2026-12-31, 06:50, 16:37",
        "2026-06-21, 04:25, 19:00",
    })
    void 東京の日の出と日の入りが国立天文台の暦と2分以内で一致する(LocalDate date, String sunrise, String sunset) {
        SunMoonCalculator.SunriseSunset times = SunMoonCalculator.sunTimes(TOKYO_NAOJ, date);

        assertWithin(times.sunrise(), at(date, sunrise));
        assertWithin(times.sunset(), at(date, sunset));
    }

    @Test
    void 日の出と日の入りの時刻はAsiaTokyoで表す() {
        SunMoonCalculator.SunriseSunset times = SunMoonCalculator.sunTimes(TOKYO_NAOJ, LocalDate.of(2026, 12, 15));

        assertThat(times.sunrise()).isNotNull();
        assertThat(times.sunset()).isNotNull();
        assertThat(times.sunrise().getZone()).isEqualTo(TOKYO);
        assertThat(times.sunset().getZone()).isEqualTo(TOKYO);
    }

    @Test
    void 極夜で日の出と日の入りを算出できない日は値なしにする() {
        // 北緯 89° の 12 月は太陽が一日中沈んでいる
        SunMoonCalculator.SunriseSunset times =
                SunMoonCalculator.sunTimes(new Coordinates(89.0, 139.7414), LocalDate.of(2026, 12, 15));

        assertThat(times.sunrise()).isNull();
        assertThat(times.sunset()).isNull();
    }

    @Test
    void 白夜で日の出と日の入りを算出できない日は値なしにする() {
        // 北緯 89° の 6 月は太陽が一日中沈まない
        SunMoonCalculator.SunriseSunset times =
                SunMoonCalculator.sunTimes(new Coordinates(89.0, 139.7414), LocalDate.of(2026, 6, 21));

        assertThat(times.sunrise()).isNull();
        assertThat(times.sunset()).isNull();
    }

    /**
     * 朔の日の正午（Asia/Tokyo）の月齢。朔の時刻の出典: 国立天文台 暦計算室「令和 8 年（2026）暦要項 朔弦望」
     * https://eco.mtk.nao.ac.jp/koyomi/yoko/2026/rekiyou263.html （中央標準時）。2026-12-15 に確認した。
     * 期待値は、その朔の時刻から正午までの経過日数。
     */
    @ParameterizedTest
    @CsvSource({
        // 朔 1 月 19 日 4 時 52 分
        "2026-01-19, 2026-01-19T04:52",
        // 朔 5 月 17 日 5 時 01 分
        "2026-05-17, 2026-05-17T05:01",
        // 朔 12 月 9 日 9 時 52 分
        "2026-12-09, 2026-12-09T09:52",
        // 朔 2 月 17 日 21 時 01 分は正午より後なので、月齢が 0〜1 になるのは翌日
        "2026-02-18, 2026-02-17T21:01",
    })
    void 既知の朔の日の正午の月齢が0から1になる(LocalDate date, LocalDateTime newMoon) {
        double expected = Duration.between(newMoon, date.atTime(12, 0)).toMinutes() / 1440.0;

        double moonAge = SunMoonCalculator.moonAgeDays(date);

        assertThat(moonAge).isBetween(0.0, 1.0);
        // 朔の時刻の計算差として 30 分まで許す
        assertThat(moonAge).isCloseTo(expected, within(30.0 / 1440));
    }

    @Test
    void 朔が正午より後の日は前の朔からの月齢になる() {
        // 朔 2 月 17 日 21 時 01 分。正午の時点ではまだ朔の前なので、1 月 19 日 4 時 52 分の朔から数える
        double expected = Duration.between(LocalDateTime.of(2026, 1, 19, 4, 52), LocalDateTime.of(2026, 2, 17, 12, 0))
                        .toMinutes()
                / 1440.0;

        double moonAge = SunMoonCalculator.moonAgeDays(LocalDate.of(2026, 2, 17));

        assertThat(moonAge).isCloseTo(expected, within(30.0 / 1440));
        assertThat(moonAge).isGreaterThan(29.0);
    }

    private static ZonedDateTime at(LocalDate date, String hhmm) {
        return date.atTime(java.time.LocalTime.parse(hhmm)).atZone(TOKYO);
    }

    private static void assertWithin(@Nullable ZonedDateTime actual, ZonedDateTime expected) {
        assertThat(actual).isNotNull();
        assertThat(Duration.between(expected, actual).abs()).isLessThanOrEqualTo(TOLERANCE);
    }
}
