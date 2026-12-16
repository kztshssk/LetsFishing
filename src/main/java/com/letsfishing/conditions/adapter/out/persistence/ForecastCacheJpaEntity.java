package com.letsfishing.conditions.adapter.out.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.EmbeddedId;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import org.jspecify.annotations.Nullable;

/**
 * {@code forecast_cache} テーブルの行（V2__create_conditions_cache.sql）。アダプタの外に出さず、出力 port の型との変換は {@link ForecastCacheAdapter} で行う。
 *
 * <p>読み出しだけに使う。書き込みは列ごとに独立して上書きするため、{@link ForecastCacheJpaRepository} の upsert（SQL）で行う。
 */
@Entity
@Table(name = "forecast_cache")
class ForecastCacheJpaEntity {

    @EmbeddedId
    private Key key;

    @Column(name = "window_start")
    private @Nullable LocalDate windowStart;

    @Column(name = "fetched_at")
    private @Nullable Instant fetchedAt;

    /** 系列の JSON（{@link SeriesJson}）。 */
    @Column(name = "payload")
    private @Nullable String payload;

    @Column(name = "last_failed_at")
    private @Nullable Instant lastFailedAt;

    @Column(name = "retry_not_before")
    private @Nullable Instant retryNotBefore;

    /** JPA のための構築子。 */
    protected ForecastCacheJpaEntity() {}

    ForecastCacheJpaEntity(
            Key key,
            @Nullable LocalDate windowStart,
            @Nullable Instant fetchedAt,
            @Nullable String payload,
            @Nullable Instant lastFailedAt,
            @Nullable Instant retryNotBefore) {
        this.key = key;
        this.windowStart = windowStart;
        this.fetchedAt = fetchedAt;
        this.payload = payload;
        this.lastFailedAt = lastFailedAt;
        this.retryNotBefore = retryNotBefore;
    }

    Key getKey() {
        return key;
    }

    @Nullable
    LocalDate getWindowStart() {
        return windowStart;
    }

    @Nullable
    Instant getFetchedAt() {
        return fetchedAt;
    }

    @Nullable
    String getPayload() {
        return payload;
    }

    @Nullable
    Instant getLastFailedAt() {
        return lastFailedAt;
    }

    @Nullable
    Instant getRetryNotBefore() {
        return retryNotBefore;
    }

    /**
     * 主キー（予報の種類、0.01 度に丸めた緯度・経度）。
     *
     * @param kind {@code ForecastKind} の定数名
     * @param latKey 0.01 度に丸めた緯度
     * @param lonKey 0.01 度に丸めた経度
     */
    @Embeddable
    record Key(
            @Column(name = "kind", length = 10) String kind,

            @Column(name = "lat_key", precision = 5, scale = 2)
            BigDecimal latKey,

            @Column(name = "lon_key", precision = 5, scale = 2)
            BigDecimal lonKey) {}
}
