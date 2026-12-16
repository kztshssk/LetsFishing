package com.letsfishing.conditions.application;

import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * 保存した予報の 1 件（{@code forecast_cache} の 1 行）。保存結果と失敗の記録を持つ。失敗だけを記録した行では保存結果がない。
 *
 * <p>保存結果が要求の期間を含むかの判定は、{@link Saved#windowStart()} から作る {@code ForecastWindow} の {@code covers(from, to)} で行う（予報の取得の方針で使う）。
 *
 * @param saved 保存結果。なければ null
 * @param lastFailedAt 最後に取得に失敗した時刻。なければ null
 * @param retryNotBefore これより前は問い合わせない時刻。なければ null
 * @param <T> {@code WeatherSeries} か {@code MarineSeries}
 */
public record CachedForecast<T>(
        @Nullable Saved<T> saved,
        @Nullable ZonedDateTime lastFailedAt,
        @Nullable ZonedDateTime retryNotBefore) {

    /**
     * 保存結果。
     *
     * @param series 取得の窓の 4 日分の系列
     * @param windowStart 保存した 4 日分の初日
     * @param fetchedAt 取得時刻
     * @param <T> {@code WeatherSeries} か {@code MarineSeries}
     */
    public record Saved<T>(T series, LocalDate windowStart, ZonedDateTime fetchedAt) {

        public Saved {
            Objects.requireNonNull(series, "series must not be null");
            Objects.requireNonNull(windowStart, "windowStart must not be null");
            Objects.requireNonNull(fetchedAt, "fetchedAt must not be null");
        }
    }
}
