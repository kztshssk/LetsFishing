package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.time.LocalDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** 予報の系列と JSON の文字列の変換を確かめる。値なし（null）を保ち、形の合わない JSON は読めないものとして扱う（要件 7.1、7.7）。 */
class SeriesJsonTest {

    private static final LocalDateTime MIDNIGHT = LocalDateTime.of(2026, 12, 15, 0, 0);

    // 1.3 の見本（布良の海洋予報）の格子点
    private static final Coordinates GRID_POINT = new Coordinates(34.958336, 139.79167);

    static WeatherSeries weatherSeries() {
        return new WeatherSeries(List.of(
                new WeatherSeries.Hour(MIDNIGHT, 3.2, 45.0, 6.1, 0.0, 3),
                new WeatherSeries.Hour(MIDNIGHT.plusHours(1), null, null, null, null, null),
                new WeatherSeries.Hour(MIDNIGHT.plusHours(2), 4.25, 350.5, null, 1.5, 61)));
    }

    static MarineSeries marineSeries() {
        return new MarineSeries(
                GRID_POINT,
                List.of(
                        new MarineSeries.Hour(MIDNIGHT, 1.2, 180.0, 7.5, 0.8, 170.0, 9.1, 0.35),
                        new MarineSeries.Hour(MIDNIGHT.plusHours(1), null, null, null, null, null, null, null),
                        new MarineSeries.Hour(MIDNIGHT.plusHours(2), 1.4, null, 8.0, null, 165.0, null, -0.12)));
    }

    @Test
    void 気象の系列をJSONにして読み戻すと値なしを含めて同じ系列になる() {
        WeatherSeries series = weatherSeries();

        assertThat(SeriesJson.readWeather(SeriesJson.write(series))).isEqualTo(series);
    }

    @Test
    void 海洋の系列をJSONにして読み戻すと格子点と値なしを含めて同じ系列になる() {
        MarineSeries series = marineSeries();

        assertThat(SeriesJson.readMarine(SeriesJson.write(series))).isEqualTo(series);
    }

    @Test
    void 空の系列も読み戻せる() {
        assertThat(SeriesJson.readWeather(SeriesJson.write(new WeatherSeries(List.of()))))
                .isEqualTo(new WeatherSeries(List.of()));
    }

    @Test
    void 値なしはnullとして書き時刻はISOの文字列で書く() {
        String json = SeriesJson.write(weatherSeries());

        assertThat(json).contains("\"windSpeedMs\":null").contains("\"time\":\"2026-12-15T01:00");
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "",
                "not json",
                "{",
                "[]",
                "{}",
                "{\"hours\":null}",
                // 項目が欠けた（形の変わった）時刻
                "{\"hours\":[{\"time\":\"2026-12-15T00:00:00\",\"windSpeedMs\":1.0}]}",
                // 知らない項目がある
                "{\"hours\":[],\"extra\":1}",
                // 時刻が読めない
                "{\"hours\":[{\"time\":\"yesterday\",\"windSpeedMs\":null,\"windDirectionDeg\":null,"
                        + "\"windGustMs\":null,\"precipitationMm\":null,\"weatherCode\":null}]}",
                // 時刻がない
                "{\"hours\":[{\"time\":null,\"windSpeedMs\":null,\"windDirectionDeg\":null,"
                        + "\"windGustMs\":null,\"precipitationMm\":null,\"weatherCode\":null}]}",
                // 本文のあとに余分な値がある
                "{\"hours\":[]} {}"
            })
    void 形の合わない気象のJSONは読めない(String json) {
        assertThatThrownBy(() -> SeriesJson.readWeather(json)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 時刻が昇順でない系列のJSONは読めない() {
        String hour0 = "{\"time\":\"2026-12-15T00:00:00\",\"windSpeedMs\":null,\"windDirectionDeg\":null,"
                + "\"windGustMs\":null,\"precipitationMm\":null,\"weatherCode\":null}";

        assertThatThrownBy(() -> SeriesJson.readWeather("{\"hours\":[" + hour0 + "," + hour0 + "]}"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 海洋のJSONを気象として読むと読めない() {
        String marine = SeriesJson.write(marineSeries());

        assertThatThrownBy(() -> SeriesJson.readWeather(marine)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 気象のJSONを海洋として読むと読めない() {
        String weather = SeriesJson.write(weatherSeries());

        assertThatThrownBy(() -> SeriesJson.readMarine(weather)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 格子点が範囲外の海洋のJSONは読めない() {
        assertThatThrownBy(() ->
                        SeriesJson.readMarine("{\"gridPoint\":{\"latitude\":91.0,\"longitude\":0.0},\"hours\":[]}"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> SeriesJson.readMarine("{\"gridPoint\":null,\"hours\":[]}"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 読めないときの例外のメッセージにJSONの本文を含めない() {
        String json = "{\"hours\":[{\"time\":\"secret-body\"}]}";

        assertThatThrownBy(() -> SeriesJson.readWeather(json))
                .isInstanceOf(IllegalArgumentException.class)
                .message()
                .doesNotContain("secret-body");
    }
}
