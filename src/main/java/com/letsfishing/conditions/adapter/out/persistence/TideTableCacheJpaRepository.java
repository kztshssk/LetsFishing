package com.letsfishing.conditions.adapter.out.persistence;

import java.time.Instant;
import org.jspecify.annotations.Nullable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/**
 * {@code tide_table_cache} テーブルの Spring Data のリポジトリ。アダプタの外では使わない。
 *
 * <p>書き込みは PostgreSQL の upsert（{@code INSERT ... ON CONFLICT DO UPDATE}）で 1 文にする。地点・年ごとに 1 行を持ち、状態・時刻・本文をすべて上書きする。同じ地点・年を同時に書いても主キーの違反にならず、後勝ちになる。
 */
interface TideTableCacheJpaRepository extends JpaRepository<TideTableCacheJpaEntity, TideTableCacheJpaEntity.Key> {

    /** 地点・年の行を、状態・時刻・本文で上書きする（本文は {@code FOUND} 以外では null）。 */
    @Modifying
    @Transactional
    @Query(value = """
            INSERT INTO tide_table_cache (station_code, year, status, checked_at, content)
            VALUES (:stationCode, :year, :status, :checkedAt, CAST(:content AS text))
            ON CONFLICT (station_code, year) DO UPDATE
            SET status = EXCLUDED.status, checked_at = EXCLUDED.checked_at, content = EXCLUDED.content
            """, nativeQuery = true)
    void upsert(
            @Param("stationCode") String stationCode,
            @Param("year") short year,
            @Param("status") String status,
            @Param("checkedAt") Instant checkedAt,
            @Param("content") @Nullable String content);
}
