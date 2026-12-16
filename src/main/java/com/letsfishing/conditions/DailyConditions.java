package com.letsfishing.conditions;

import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.List;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 1 日ごとの条件データ。満干のリストは変更できない形で持つ。
 *
 * @param date 日付（Asia/Tokyo の暦日）
 * @param highTides 満潮。最大 4 回、時刻の昇順。潮汐が欠損なら空
 * @param lowTides 干潮。最大 4 回、時刻の昇順。潮汐が欠損なら空
 * @param tideEventsEstimated 代替の潮位の極値から推定した満干なら true
 * @param sunrise 日の出（Asia/Tokyo）。算出できなければ null
 * @param sunset 日の入り（Asia/Tokyo）。算出できなければ null
 * @param moonAgeDays その日の正午（Asia/Tokyo）の月齢（日）
 * @param tidePhase 潮回り
 */
@NamedInterface("query")
public record DailyConditions(
        LocalDate date,
        List<TideEvent> highTides,
        List<TideEvent> lowTides,
        boolean tideEventsEstimated,
        @Nullable ZonedDateTime sunrise,
        @Nullable ZonedDateTime sunset,
        double moonAgeDays,
        TidePhase tidePhase) {

    public DailyConditions {
        highTides = List.copyOf(highTides);
        lowTides = List.copyOf(lowTides);
    }
}
