package com.letsfishing.conditions.domain;

import com.letsfishing.core.Coordinates;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import org.jspecify.annotations.Nullable;
import org.shredzone.commons.suncalc.MoonPhase;
import org.shredzone.commons.suncalc.SunTimes;

/**
 * 日の出・日の入りと月齢を、外部ソースに依存せずに求める（要件 6.1、6.2、6.4、6.5）。計算は commons-suncalc で行う。
 *
 * <ul>
 *   <li>日の出・日の入りは、その日の 0 時（Asia/Tokyo）から 24 時間の範囲で探す。見つからなければ値なし
 *   <li>月齢は、その日の正午（Asia/Tokyo）の直前の朔からの経過日数
 * </ul>
 */
public final class SunMoonCalculator {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    // 朔望月（約 29.27〜29.83 日）より長く遡れば、正午の前の朔が必ず 1 つ以上入る
    private static final int SEARCH_DAYS_BACK = 30;

    private static final double MINUTES_PER_DAY = 24 * 60;

    private SunMoonCalculator() {}

    /**
     * その日の日の出と日の入り。
     *
     * @param sunrise 日の出（Asia/Tokyo）。その日に日の出がなければ値なし
     * @param sunset 日の入り（Asia/Tokyo）。その日に日の入りがなければ値なし
     */
    public record SunriseSunset(
            @Nullable ZonedDateTime sunrise, @Nullable ZonedDateTime sunset) {}

    /** 指定座標・日付の日の出と日の入りを求める。 */
    public static SunriseSunset sunTimes(Coordinates coordinates, LocalDate date) {
        SunTimes times = SunTimes.compute()
                .on(date.atStartOfDay(TOKYO))
                .at(coordinates.latitude(), coordinates.longitude())
                .oneDay()
                .execute();
        return new SunriseSunset(inTokyo(times.getRise()), inTokyo(times.getSet()));
    }

    /** その日の正午（Asia/Tokyo）の月齢（直前の朔からの経過日数）を求める。 */
    public static double moonAgeDays(LocalDate date) {
        ZonedDateTime noon = date.atTime(12, 0).atZone(TOKYO);
        ZonedDateTime newMoon = nextNewMoon(noon.minusDays(SEARCH_DAYS_BACK));
        while (true) {
            // 求めた朔の 1 日後から次の朔を探す（同じ朔を二度見つけないため）
            ZonedDateTime next = nextNewMoon(newMoon.plusDays(1));
            if (next.isAfter(noon)) {
                break;
            }
            newMoon = next;
        }
        return Duration.between(newMoon, noon).toSeconds() / 60.0 / MINUTES_PER_DAY;
    }

    private static ZonedDateTime nextNewMoon(ZonedDateTime from) {
        return MoonPhase.compute()
                .phase(MoonPhase.Phase.NEW_MOON)
                .on(from)
                .execute()
                .getTime()
                .withZoneSameInstant(TOKYO);
    }

    private static @Nullable ZonedDateTime inTokyo(@Nullable ZonedDateTime time) {
        return time == null ? null : time.withZoneSameInstant(TOKYO);
    }
}
