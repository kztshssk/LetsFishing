package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.conditions.TideEvent;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;

class TideExtremaEstimatorTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final LocalDate DAY = LocalDate.of(2026, 12, 15);

    // 半日周潮（M2 分潮）の周期（時間）
    private static final double PERIOD_HOURS = 12.42;

    /** 3 時に満潮になる振幅 100 cm の正弦波を、DAY の 0 時から 1 時間ごとに hours 個。 */
    private static List<@Nullable Double> sine(int hours) {
        List<@Nullable Double> series = new ArrayList<>();
        for (int i = 0; i < hours; i++) {
            series.add(100 * Math.cos(2 * Math.PI * (i - 3) / PERIOD_HOURS));
        }
        return series;
    }

    private static List<@Nullable Double> series(@Nullable Double... values) {
        return Arrays.asList(values);
    }

    private static ZonedDateTime hour(int hoursFromStart) {
        return DAY.atStartOfDay().plusHours(hoursFromStart).atZone(TOKYO);
    }

    private static List<Integer> hoursOf(List<TideEvent> events) {
        return events.stream()
                .map(e -> (int) Duration.between(hour(0), e.time()).toHours())
                .toList();
    }

    @Test
    void 正弦波の系列から満干を推定する() {
        TideExtremaEstimator.Extrema extrema = TideExtremaEstimator.estimate(DAY, sine(48));

        // 満潮は 3、15.42、27.84、40.26 時、干潮は 9.21、21.63、34.05、46.47 時。最も近い毎時の値が極値になる
        assertThat(hoursOf(extrema.highs())).containsExactly(3, 15, 28, 40);
        assertThat(hoursOf(extrema.lows())).containsExactly(9, 22, 34, 46);
        assertThat(extrema.highs().get(0)).isEqualTo(new TideEvent(hour(3), 100.0));
        assertThat(extrema.highs()).allMatch(e -> e.tideCm() > 95);
        assertThat(extrema.lows()).allMatch(e -> e.tideCm() < -95);
        assertThat(extrema.highs()).allMatch(e -> e.time().getZone().equals(TOKYO));
    }

    @Test
    void 平らな区間は最初の時刻を採る() {
        TideExtremaEstimator.Extrema extrema =
                TideExtremaEstimator.estimate(DAY, series(1.0, 2.0, 5.0, 5.0, 5.0, 3.0, 0.0, 0.0, 4.0));

        assertThat(extrema.highs()).containsExactly(new TideEvent(hour(2), 5.0));
        assertThat(extrema.lows()).containsExactly(new TideEvent(hour(6), 0.0));
    }

    @Test
    void 上がり続ける途中の平らな区間は極値にしない() {
        TideExtremaEstimator.Extrema extrema = TideExtremaEstimator.estimate(DAY, series(1.0, 2.0, 2.0, 3.0, 4.0));

        assertThat(extrema.highs()).isEmpty();
        assertThat(extrema.lows()).isEmpty();
    }

    @Test
    void 系列の両端と値なしに接する時刻は極値にしない() {
        TideExtremaEstimator.Extrema extrema =
                TideExtremaEstimator.estimate(DAY, series(9.0, 1.0, 5.0, null, 8.0, 2.0, 7.0, 0.0));

        // 0 時と 7 時は端、2 時と 4 時は値なしに接する
        assertThat(extrema.lows()).containsExactly(new TideEvent(hour(1), 1.0), new TideEvent(hour(5), 2.0));
        assertThat(extrema.highs()).containsExactly(new TideEvent(hour(6), 7.0));
    }

    @Test
    void 満干はそれぞれ1日最大4回() {
        // 1 時間ごとに上下する系列。極大・極小は 1 日 11〜12 回ずつ現れる
        List<@Nullable Double> zigzag = new ArrayList<>();
        for (int i = 0; i < 48; i++) {
            zigzag.add(i % 2 == 0 ? 0.0 : 10.0);
        }

        TideExtremaEstimator.Extrema extrema = TideExtremaEstimator.estimate(DAY, zigzag);

        assertThat(extrema.highs())
                .filteredOn(e -> e.time().toLocalDate().equals(DAY))
                .hasSize(4);
        assertThat(extrema.highs())
                .filteredOn(e -> e.time().toLocalDate().equals(DAY.plusDays(1)))
                .hasSize(4);
        assertThat(extrema.lows())
                .filteredOn(e -> e.time().toLocalDate().equals(DAY))
                .hasSize(4);
        assertThat(extrema.lows())
                .filteredOn(e -> e.time().toLocalDate().equals(DAY.plusDays(1)))
                .hasSize(4);
        // 時刻の早いものから採る
        assertThat(hoursOf(extrema.highs())).startsWith(1, 3, 5, 7, 25);
        assertThat(hoursOf(extrema.lows())).startsWith(2, 4, 6, 8, 24);
    }

    @Test
    void 空の系列では満干なし() {
        TideExtremaEstimator.Extrema extrema = TideExtremaEstimator.estimate(DAY, List.of());

        assertThat(extrema.highs()).isEmpty();
        assertThat(extrema.lows()).isEmpty();
    }
}
