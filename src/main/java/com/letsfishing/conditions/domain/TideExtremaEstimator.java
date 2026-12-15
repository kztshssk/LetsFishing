package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TideEvent;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.jspecify.annotations.Nullable;

/**
 * 毎時の潮位の系列から、極大・極小で満潮・干潮を推定する（要件 5.4。代替の潮位のときに使う）。
 *
 * <ul>
 *   <li>前後の時刻より高い（低い）時刻を極大（極小）とする。同じ値が続く平らな区間は、区間の前後と比べ、区間の最初の時刻を採る
 *   <li>系列の両端と、前後に値なしがある時刻は、比べられないので極値にしない
 *   <li>満潮・干潮はそれぞれ 1 日最大 4 回。超える分は時刻の遅いものを除く
 * </ul>
 */
public final class TideExtremaEstimator {

    private static final int MAX_EVENTS_PER_DAY = 4;

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    private TideExtremaEstimator() {}

    /**
     * 推定した満潮と干潮。
     *
     * @param highs 満潮（時刻の昇順）
     * @param lows 干潮（時刻の昇順）
     */
    public record Extrema(List<TideEvent> highs, List<TideEvent> lows) {

        public Extrema {
            highs = List.copyOf(highs);
            lows = List.copyOf(lows);
        }
    }

    /**
     * 満潮と干潮を推定する。
     *
     * @param firstDate 系列の最初の値の日付。最初の値はその日の 0 時（Asia/Tokyo）
     * @param hourlyTideCm 1 時間ごとの潮位（cm）。値なしを含んでよい
     * @return 推定した満潮と干潮。時刻は Asia/Tokyo
     */
    public static Extrema estimate(LocalDate firstDate, List<@Nullable Double> hourlyTideCm) {
        LocalDateTime start = firstDate.atStartOfDay();
        List<TideEvent> highs = new ArrayList<>();
        List<TideEvent> lows = new ArrayList<>();
        Map<LocalDate, Integer> highsPerDay = new HashMap<>();
        Map<LocalDate, Integer> lowsPerDay = new HashMap<>();

        int i = 1;
        while (i < hourlyTideCm.size() - 1) {
            Double value = hourlyTideCm.get(i);
            if (value == null) {
                i++;
                continue;
            }
            // 同じ値が続く平らな区間の最後
            int last = i;
            while (last + 1 < hourlyTideCm.size() && value.equals(hourlyTideCm.get(last + 1))) {
                last++;
            }
            Double before = hourlyTideCm.get(i - 1);
            Double after = last + 1 < hourlyTideCm.size() ? hourlyTideCm.get(last + 1) : null;
            if (before != null && after != null) {
                LocalDateTime time = start.plusHours(i);
                if (value > before && value > after) {
                    add(highs, highsPerDay, time, value);
                } else if (value < before && value < after) {
                    add(lows, lowsPerDay, time, value);
                }
            }
            i = last + 1;
        }
        return new Extrema(highs, lows);
    }

    private static void add(List<TideEvent> events, Map<LocalDate, Integer> perDay, LocalDateTime time, double value) {
        int count = perDay.merge(time.toLocalDate(), 1, Integer::sum);
        if (count <= MAX_EVENTS_PER_DAY) {
            events.add(new TideEvent(time.atZone(TOKYO), value));
        }
    }
}
