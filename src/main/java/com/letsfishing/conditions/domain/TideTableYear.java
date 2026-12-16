package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TideEvent;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.TreeMap;
import org.jspecify.annotations.Nullable;

/**
 * 気象庁の潮位表の 1 地点・1 年分の解析結果。日ごとの毎時潮位と満干を持つ。
 *
 * <p>潮位は潮位表基準面からの高さ（cm）。
 *
 * @param stationCode 地点記号
 * @param year 年
 * @param days 日ごとの値（日付の昇順）。潮位表に載っている日だけ
 */
public record TideTableYear(String stationCode, int year, Map<LocalDate, Day> days) {

    public TideTableYear {
        days = Collections.unmodifiableMap(new TreeMap<>(days));
    }

    /**
     * その日の値。
     *
     * @param date 日付
     * @return 潮位表に載っていなければ空
     */
    public Optional<Day> day(LocalDate date) {
        return Optional.ofNullable(days.get(date));
    }

    /**
     * 潮位表の 1 日分。
     *
     * @param date 日付
     * @param tideCm 0 時から 23 時までの毎時潮位（cm）24 個。潮位表で欠けている（999）時刻は値なし
     * @param highTides 満潮。最大 4 回、空き枠を除く
     * @param lowTides 干潮。最大 4 回、空き枠を除く
     */
    public record Day(
            LocalDate date, List<@Nullable Integer> tideCm, List<TideEvent> highTides, List<TideEvent> lowTides) {

        public Day {
            if (tideCm.size() != 24) {
                throw new IllegalArgumentException("tideCm must have 24 values: " + tideCm.size());
            }
            // 値なしを含むため List.copyOf は使えない
            tideCm = Collections.unmodifiableList(new ArrayList<>(tideCm));
            highTides = List.copyOf(highTides);
            lowTides = List.copyOf(lowTides);
        }

        /** 24 時刻すべての潮位がそろっていれば true。 */
        public boolean isComplete() {
            return !tideCm.contains(null);
        }
    }
}
