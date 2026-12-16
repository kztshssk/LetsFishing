package com.letsfishing.conditions.application;

import java.time.ZonedDateTime;
import java.util.Objects;

/**
 * 保存した潮位表の 1 件（{@code tide_table_cache} の 1 行）。本文・掲載なし・失敗のどれかと、その時刻を持つ。
 *
 * <p>sealed なので、{@code default} のない switch では 3 つの場合をすべて扱わないとコンパイルできない。
 */
public sealed interface CachedTideTable {

    /**
     * 潮位表の本文（{@code FOUND}）。
     *
     * @param text 潮位表のテキスト
     * @param fetchedAt 取得時刻
     */
    record Found(String text, ZonedDateTime fetchedAt) implements CachedTideTable {

        public Found {
            Objects.requireNonNull(text, "text must not be null");
            Objects.requireNonNull(fetchedAt, "fetchedAt must not be null");
        }
    }

    /**
     * 潮位表が掲載されていなかった（{@code NOT_PUBLISHED}、要件 7.5）。
     *
     * @param checkedAt 掲載なしを確かめた時刻
     */
    record NotPublished(ZonedDateTime checkedAt) implements CachedTideTable {

        public NotPublished {
            Objects.requireNonNull(checkedAt, "checkedAt must not be null");
        }
    }

    /**
     * 取得に失敗した（{@code FAILED}）。
     *
     * @param failedAt 失敗した時刻
     */
    record Failed(ZonedDateTime failedAt) implements CachedTideTable {

        public Failed {
            Objects.requireNonNull(failedAt, "failedAt must not be null");
        }
    }
}
