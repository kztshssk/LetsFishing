package com.letsfishing.conditions.adapter.out.persistence;

import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.cfg.DateTimeFeature;
import tools.jackson.databind.json.JsonMapper;

/**
 * 予報の系列（{@link WeatherSeries}・{@link MarineSeries}）と、{@code forecast_cache.payload} に保存する JSON の文字列の変換（Jackson）。
 *
 * <p>JSON の形は系列の record の項目名のまま（{@code {"hours":[{"time":"2026-12-15T00:00:00","windSpeedMs":3.2,...}]}}、海洋は
 * {@code gridPoint} の {@code latitude}・{@code longitude} を足す）。時刻は ISO の地方時の文字列、値なしは {@code null} として書く。
 *
 * <p>形の変わった JSON（項目の過不足、型の違い、系列の約束に反する値）は黙って読み替えず、読めないものとして {@link IllegalArgumentException} にする。呼び出し元はこれを「保存結果なし」として扱い、取り直す。アプリ全体の
 * {@code JsonMapper} の設定に左右されないよう、専用の設定を持つ。
 */
final class SeriesJson {

    private static final JsonMapper MAPPER = JsonMapper.builder()
            .disable(DateTimeFeature.WRITE_DATES_AS_TIMESTAMPS)
            .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .enable(DeserializationFeature.FAIL_ON_MISSING_CREATOR_PROPERTIES)
            .enable(DeserializationFeature.FAIL_ON_NULL_FOR_PRIMITIVES)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .build();

    private SeriesJson() {}

    /** 気象の系列を JSON の文字列にする。 */
    static String write(WeatherSeries series) {
        return MAPPER.writeValueAsString(series);
    }

    /** 海洋の系列を JSON の文字列にする。 */
    static String write(MarineSeries series) {
        return MAPPER.writeValueAsString(series);
    }

    /**
     * JSON の文字列から気象の系列を読む。
     *
     * @throws IllegalArgumentException 形の合わない JSON のとき。メッセージに JSON の本文を含めない
     */
    static WeatherSeries readWeather(String json) {
        return read(json, WeatherSeries.class);
    }

    /**
     * JSON の文字列から海洋の系列を読む。
     *
     * @throws IllegalArgumentException 形の合わない JSON のとき。メッセージに JSON の本文を含めない
     */
    static MarineSeries readMarine(String json) {
        return read(json, MarineSeries.class);
    }

    private static <T> T read(String json, Class<T> type) {
        T value;
        try {
            value = MAPPER.readValue(json, type);
        } catch (JacksonException | IllegalArgumentException | NullPointerException e) {
            // Jackson の例外のメッセージには JSON の断片が入りうるので、型の名前だけにする
            throw new IllegalArgumentException("unreadable " + type.getSimpleName() + " JSON", e);
        }
        if (value == null) {
            throw new IllegalArgumentException("unreadable " + type.getSimpleName() + " JSON: null");
        }
        return value;
    }
}
