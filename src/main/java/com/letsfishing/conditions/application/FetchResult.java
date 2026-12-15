package com.letsfishing.conditions.application;

import com.letsfishing.conditions.SourceProblem;
import java.time.Duration;
import java.time.ZonedDateTime;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * 外部ソースからの取得の結果。取得できた／できなかった（理由付き）の 2 つだけで、外部の障害を例外でなく値で返す（error-handling.md、要件 8.2）。
 *
 * <p>sealed なので、{@code default} のない switch では両方の場合を扱わないとコンパイルできない。
 *
 * @param <T> 取得した値の型
 */
public sealed interface FetchResult<T> {

    /**
     * 取得できた。
     *
     * @param value 取得した値
     * @param fetchedAt 取得時刻
     */
    record Fetched<T>(T value, ZonedDateTime fetchedAt) implements FetchResult<T> {

        public Fetched {
            Objects.requireNonNull(value, "value must not be null");
            Objects.requireNonNull(fetchedAt, "fetchedAt must not be null");
        }
    }

    /**
     * 取得できなかった。
     *
     * @param reason 理由（時間切れ、利用上限、障害、形式の誤り）
     * @param retryAfter 利用上限（429）の {@code Retry-After} で示された、次に問い合わせてよいまでの時間。なければ null
     */
    record Failed<T>(SourceProblem reason, @Nullable Duration retryAfter) implements FetchResult<T> {

        /**
         * @throws IllegalArgumentException {@code retryAfter} が負のとき
         */
        public Failed {
            Objects.requireNonNull(reason, "reason must not be null");
            if (retryAfter != null && retryAfter.isNegative()) {
                throw new IllegalArgumentException("retryAfter must not be negative: " + retryAfter);
            }
        }
    }
}
