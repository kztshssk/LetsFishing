package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.SourceStatus;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * 予報の系列と取得状態の組。予報の取得の方針（application の {@code CachedForecastSource}）が返し、{@link ConditionsAssembler} が受け取る。
 *
 * <p>domain は application に依存できないので、design が application に置くこの型を domain に置く。
 *
 * @param series 要求の期間をまかなう系列。値がなければ null
 * @param status そのソースの取得状態
 * @param <T> {@link WeatherSeries} か {@link MarineSeries}
 */
public record SourcedSeries<T>(@Nullable T series, SourceStatus status) {

    public SourcedSeries {
        Objects.requireNonNull(status, "status must not be null");
    }
}
