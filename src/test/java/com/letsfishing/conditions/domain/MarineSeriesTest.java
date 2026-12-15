package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

class MarineSeriesTest {

    private static final LocalDateTime MIDNIGHT = LocalDateTime.of(2026, 12, 15, 0, 0);

    // 1.3 の見本（布良の海洋予報）の格子点
    private static final Coordinates GRID_POINT = new Coordinates(34.958336, 139.79167);

    private static MarineSeries.Hour hour(LocalDateTime time) {
        return new MarineSeries.Hour(time, 1.2, 180.0, 7.5, 0.8, 170.0, 9.1, 0.35);
    }

    @Test
    void 格子点と時刻ごとの値を持つ() {
        MarineSeries series = new MarineSeries(GRID_POINT, List.of(hour(MIDNIGHT), hour(MIDNIGHT.plusHours(1))));

        assertThat(series.gridPoint()).isEqualTo(GRID_POINT);
        assertThat(series.at(MIDNIGHT.plusHours(1))).contains(hour(MIDNIGHT.plusHours(1)));
        assertThat(series.at(MIDNIGHT))
                .hasValueSatisfying(h -> assertThat(h.seaLevelHeightMslM()).isEqualTo(0.35));
    }

    @Test
    void 系列にない時刻は空() {
        MarineSeries series = new MarineSeries(GRID_POINT, List.of(hour(MIDNIGHT)));

        assertThat(series.at(MIDNIGHT.plusHours(1))).isEmpty();
    }

    @Test
    void 値なしの項目はnullのまま持つ() {
        MarineSeries.Hour missing = new MarineSeries.Hour(MIDNIGHT, null, null, null, null, null, null, null);

        MarineSeries series = new MarineSeries(GRID_POINT, List.of(missing));

        assertThat(series.at(MIDNIGHT)).hasValueSatisfying(h -> {
            assertThat(h.waveHeightM()).isNull();
            assertThat(h.waveDirectionDeg()).isNull();
            assertThat(h.wavePeriodS()).isNull();
            assertThat(h.swellWaveHeightM()).isNull();
            assertThat(h.swellWaveDirectionDeg()).isNull();
            assertThat(h.swellWavePeriodS()).isNull();
            assertThat(h.seaLevelHeightMslM()).isNull();
        });
    }

    @Test
    void 時刻が昇順でないか重なる系列は作らない() {
        assertThatThrownBy(() -> new MarineSeries(GRID_POINT, List.of(hour(MIDNIGHT.plusHours(1)), hour(MIDNIGHT))))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new MarineSeries(GRID_POINT, List.of(hour(MIDNIGHT), hour(MIDNIGHT))))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 渡したリストを後から変えても系列は変わらない() {
        List<MarineSeries.Hour> hours = new ArrayList<>(List.of(hour(MIDNIGHT)));
        MarineSeries series = new MarineSeries(GRID_POINT, hours);

        hours.add(hour(MIDNIGHT.plusHours(1)));

        assertThat(series.hours()).hasSize(1);
    }
}
