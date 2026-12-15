package com.letsfishing.conditions.adapter.out.external;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;
import org.jspecify.annotations.Nullable;

/**
 * Open-Meteo の応答の JSON を受ける record（research.md「確かめた結果（タスク 1.3）」）。使わない項目は無視する。
 *
 * <p>項目がなければ null になる。必須の項目の確かめと配列の長さの照合は、ドメインの系列に変えるときに行う（要件 8.5）。
 */
final class OpenMeteoResponses {

    private OpenMeteoResponses() {}

    /**
     * 気象予報（{@code /v1/forecast}）の応答。
     *
     * @param hourly 時間別の値
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record WeatherForecast(@Nullable WeatherHourly hourly) {}

    /**
     * 気象予報の時間別の値。各変数は {@code time} と同じ長さの配列で、値なしは null（要件 2.3）。
     *
     * @param time 時刻（地方時、{@code 2026-12-15T00:00} の形）
     * @param windSpeed10m 風速（m/s）
     * @param windDirection10m 風向（度）
     * @param windGusts10m 最大瞬間風速（m/s）
     * @param precipitation 降水量（mm）
     * @param weatherCode WMO 天気コード
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record WeatherHourly(
            @Nullable List<@Nullable String> time,
            @JsonProperty("wind_speed_10m") @Nullable List<@Nullable Double> windSpeed10m,
            @JsonProperty("wind_direction_10m") @Nullable List<@Nullable Double> windDirection10m,
            @JsonProperty("wind_gusts_10m") @Nullable List<@Nullable Double> windGusts10m,
            @Nullable List<@Nullable Double> precipitation,
            @JsonProperty("weather_code") @Nullable List<@Nullable Integer> weatherCode) {}
}
