package com.letsfishing.conditions.adapter.out.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import jakarta.persistence.EmbeddedId;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;
import java.time.Instant;
import org.jspecify.annotations.Nullable;

/**
 * {@code tide_table_cache} テーブルの行（V2__create_conditions_cache.sql）。アダプタの外に出さず、出力 port の型との変換は {@link TideTableCacheAdapter} で行う。
 *
 * <p>読み出しだけに使う。書き込みは同時の書き込みでも主キーの違反にならないよう、{@link TideTableCacheJpaRepository} の upsert（SQL）で行う。
 */
@Entity
@Table(name = "tide_table_cache")
class TideTableCacheJpaEntity {

    @EmbeddedId
    private Key key;

    /** {@code FOUND}、{@code NOT_PUBLISHED}、{@code FAILED} のどれか（表の CHECK 制約）。 */
    @Column(name = "status", nullable = false, length = 15)
    private String status;

    /** 取得・確認・失敗の時刻。 */
    @Column(name = "checked_at", nullable = false)
    private Instant checkedAt;

    /** 潮位表のテキスト（{@code FOUND} のとき）。 */
    @Column(name = "content")
    private @Nullable String content;

    /** JPA のための構築子。 */
    protected TideTableCacheJpaEntity() {}

    TideTableCacheJpaEntity(Key key, String status, Instant checkedAt, @Nullable String content) {
        this.key = key;
        this.status = status;
        this.checkedAt = checkedAt;
        this.content = content;
    }

    Key getKey() {
        return key;
    }

    String getStatus() {
        return status;
    }

    Instant getCheckedAt() {
        return checkedAt;
    }

    @Nullable
    String getContent() {
        return content;
    }

    /**
     * 主キー（地点記号、年）。
     *
     * @param stationCode 地点記号
     * @param year 年（列が smallint なので short で持つ）
     */
    @Embeddable
    record Key(
            @Column(name = "station_code", length = 2) String stationCode,

            @Column(name = "year") short year) {}
}
