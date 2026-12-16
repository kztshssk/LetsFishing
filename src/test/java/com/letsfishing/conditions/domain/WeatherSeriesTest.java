package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

class WeatherSeriesTest {

    private static final LocalDateTime MIDNIGHT = LocalDateTime.of(2026, 12, 15, 0, 0);

    private static WeatherSeries.Hour hour(LocalDateTime time) {
        return new WeatherSeries.Hour(time, 7.74, 29.0, 12.3, 0.0, 3);
    }

    @Test
    void 時刻ごとの値を時刻で引ける() {
        WeatherSeries series = new WeatherSeries(List.of(hour(MIDNIGHT), hour(MIDNIGHT.plusHours(1))));

        assertThat(series.hours()).hasSize(2);
        assertThat(series.at(MIDNIGHT.plusHours(1))).contains(hour(MIDNIGHT.plusHours(1)));
    }

    @Test
    void 系列にない時刻は空() {
        WeatherSeries series = new WeatherSeries(List.of(hour(MIDNIGHT)));

        assertThat(series.at(MIDNIGHT.minusHours(1))).isEmpty();
        assertThat(series.at(MIDNIGHT.plusHours(1))).isEmpty();
    }

    @Test
    void 値なしの項目はnullのまま持つ() {
        WeatherSeries.Hour missing = new WeatherSeries.Hour(MIDNIGHT, null, null, null, null, null);

        WeatherSeries series = new WeatherSeries(List.of(missing));

        assertThat(series.at(MIDNIGHT)).hasValueSatisfying(h -> {
            assertThat(h.windSpeedMs()).isNull();
            assertThat(h.windDirectionDeg()).isNull();
            assertThat(h.windGustMs()).isNull();
            assertThat(h.precipitationMm()).isNull();
            assertThat(h.weatherCode()).isNull();
        });
    }

    @Test
    void 時刻が昇順でないか重なる系列は作らない() {
        assertThatThrownBy(() -> new WeatherSeries(List.of(hour(MIDNIGHT.plusHours(1)), hour(MIDNIGHT))))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new WeatherSeries(List.of(hour(MIDNIGHT), hour(MIDNIGHT))))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 渡したリストを後から変えても系列は変わらない() {
        List<WeatherSeries.Hour> hours = new ArrayList<>(List.of(hour(MIDNIGHT)));
        WeatherSeries series = new WeatherSeries(hours);

        hours.add(hour(MIDNIGHT.plusHours(1)));

        assertThat(series.hours()).hasSize(1);
        assertThatThrownBy(() -> series.hours().add(hour(MIDNIGHT.plusHours(2))))
                .isInstanceOf(UnsupportedOperationException.class);
    }
}
