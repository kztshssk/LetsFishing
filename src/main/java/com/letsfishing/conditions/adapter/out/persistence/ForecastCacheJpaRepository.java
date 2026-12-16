package com.letsfishing.conditions.adapter.out.persistence;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import org.jspecify.annotations.Nullable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/**
 * {@code forecast_cache} テーブルの Spring Data のリポジトリ。アダプタの外では使わない。
 *
 * <p>書き込みは PostgreSQL の upsert（{@code INSERT ... ON CONFLICT DO UPDATE}）で 1 文にする。保存結果の列と失敗の記録の列をそれぞれ独立して上書きし、片方の書き込みで他方を消さない。同じキーを同時に書いても主キーの違反にならず、後勝ちになる。
 */
interface ForecastCacheJpaRepository extends JpaRepository<ForecastCacheJpaEntity, ForecastCacheJpaEntity.Key> {

    /** 保存結果（初日、取得時刻、系列の JSON）だけを上書きする。失敗の記録の列は変えない。 */
    @Modifying
    @Transactional
    @Query(value = """
            INSERT INTO forecast_cache (kind, lat_key, lon_key, window_start, fetched_at, payload)
            VALUES (:kind, :latKey, :lonKey, :windowStart, :fetchedAt, :payload)
            ON CONFLICT (kind, lat_key, lon_key) DO UPDATE
            SET window_start = EXCLUDED.window_start, fetched_at = EXCLUDED.fetched_at, payload = EXCLUDED.payload
            """, nativeQuery = true)
    void upsertSaved(
            @Param("kind") String kind,
            @Param("latKey") BigDecimal latKey,
            @Param("lonKey") BigDecimal lonKey,
            @Param("windowStart") LocalDate windowStart,
            @Param("fetchedAt") Instant fetchedAt,
            @Param("payload") String payload);

    /** 失敗の記録（失敗の時刻、次に問い合わせてよい時刻）だけを上書きする。保存結果の列は変えない。 */
    @Modifying
    @Transactional
    @Query(value = """
            INSERT INTO forecast_cache (kind, lat_key, lon_key, last_failed_at, retry_not_before)
            VALUES (:kind, :latKey, :lonKey, :failedAt, CAST(:retryNotBefore AS timestamptz))
            ON CONFLICT (kind, lat_key, lon_key) DO UPDATE
            SET last_failed_at = EXCLUDED.last_failed_at, retry_not_before = EXCLUDED.retry_not_before
            """, nativeQuery = true)
    void upsertFailure(
            @Param("kind") String kind,
            @Param("latKey") BigDecimal latKey,
            @Param("lonKey") BigDecimal lonKey,
            @Param("failedAt") Instant failedAt,
            @Param("retryNotBefore") @Nullable Instant retryNotBefore);
}
