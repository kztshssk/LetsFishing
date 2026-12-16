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

    /**
     * 海洋予報（{@code /v1/marine}）の応答。
     *
     * @param latitude 値を返した格子点の緯度（指定座標ではない、要件 3.2）
     * @param longitude 値を返した格子点の経度
     * @param hourly 時間別の値
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record MarineForecast(
            @Nullable Double latitude,
            @Nullable Double longitude,
            @Nullable MarineHourly hourly) {}

    /**
     * 海洋予報の時間別の値。各変数は {@code time} と同じ長さの配列で、値なしは null（要件 3.4）。
     *
     * @param time 時刻（地方時、{@code 2026-12-15T00:00} の形）
     * @param waveHeight 有義波高（m）
     * @param waveDirection 波向（度）
     * @param wavePeriod 波の周期（秒）
     * @param swellWaveHeight うねりの波高（m）
     * @param swellWaveDirection うねりの波向（度）
     * @param swellWavePeriod うねりの周期（秒）
     * @param seaLevelHeightMsl 平均海面からの海面高度（m）
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record MarineHourly(
            @Nullable List<@Nullable String> time,
            @JsonProperty("wave_height") @Nullable List<@Nullable Double> waveHeight,
            @JsonProperty("wave_direction") @Nullable List<@Nullable Double> waveDirection,
            @JsonProperty("wave_period") @Nullable List<@Nullable Double> wavePeriod,
            @JsonProperty("swell_wave_height") @Nullable List<@Nullable Double> swellWaveHeight,
            @JsonProperty("swell_wave_direction") @Nullable List<@Nullable Double> swellWaveDirection,
            @JsonProperty("swell_wave_period") @Nullable List<@Nullable Double> swellWavePeriod,
            @JsonProperty("sea_level_height_msl") @Nullable List<@Nullable Double> seaLevelHeightMsl) {}
}
