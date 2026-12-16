package com.letsfishing.conditions.adapter.out.external;

import com.letsfishing.conditions.SourceProblem;
import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.Objects;
import org.jspecify.annotations.Nullable;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.client.UnknownContentTypeException;
import tools.jackson.core.JacksonException;

/**
 * 技術の例外と HTTP ステータスを、取得の問題（{@link SourceProblem}）に変える（design「外部 API のクライアント」、要件 8.2、8.3、8.5）。
 * 3 つの外部 API のクライアントで共有する。
 *
 * <ul>
 *   <li>429 → {@code RATE_LIMITED}（{@code Retry-After} があれば渡す）
 *   <li>その他の 2xx 以外のステータス → {@code UPSTREAM_ERROR}
 *   <li>時間切れの例外、または時間切れの値を過ぎてからの失敗（本文の途中での打ち切り）→ {@code TIMEOUT}
 *   <li>JSON の解析の失敗・想定外の Content-Type・必須の項目がない・配列の長さが合わない・時刻が読めない → {@code MALFORMED_RESPONSE}
 *   <li>接続の失敗など、その他の通信の失敗 → {@code UPSTREAM_ERROR}
 * </ul>
 */
final class ExternalFailures {

    private ExternalFailures() {}

    /**
     * 分類の結果。
     *
     * @param problem 取得の問題
     * @param retryAfter 429 の {@code Retry-After} が示す時間。なければ null
     */
    record Failure(SourceProblem problem, @Nullable Duration retryAfter) {

        Failure {
            Objects.requireNonNull(problem, "problem must not be null");
        }
    }

    /**
     * 2xx 以外の応答のステータスで分類する。
     *
     * @param status HTTP ステータス
     * @param headers 応答のヘッダー
     * @param clock {@code Retry-After} が日時のときの今
     * @return 分類の結果
     */
    static Failure ofStatus(int status, HttpHeaders headers, Clock clock) {
        if (status == HttpStatus.TOO_MANY_REQUESTS.value()) {
            return new Failure(SourceProblem.RATE_LIMITED, retryAfter(headers, clock));
        }
        return new Failure(SourceProblem.UPSTREAM_ERROR, null);
    }

    /**
     * 応答のステータスを得た後か、得られずに起きた例外で分類する。
     *
     * @param failure 起きた例外
     * @param elapsed 要求の開始からかかった時間
     * @param timeout 設定の時間切れ
     * @return 分類の結果
     */
    static Failure ofException(Throwable failure, Duration elapsed, Duration timeout) {
        if (isTimeout(failure) || elapsed.compareTo(timeout) >= 0) {
            // 本文の途中で時間切れになると、ストリームが閉じられて読み取りの例外になるので、かかった時間でも判定する
            return new Failure(SourceProblem.TIMEOUT, null);
        }
        if (isMalformed(failure)) {
            return new Failure(SourceProblem.MALFORMED_RESPONSE, null);
        }
        return new Failure(SourceProblem.UPSTREAM_ERROR, null);
    }

    /**
     * {@code Retry-After} を時間に変える。秒数か HTTP の日時の両方を受け付ける。
     *
     * @return 次に問い合わせてよいまでの時間。ヘッダーがないか読めなければ null。過去の日時なら 0
     */
    static @Nullable Duration retryAfter(HttpHeaders headers, Clock clock) {
        String value = headers.getFirst(HttpHeaders.RETRY_AFTER);
        if (value == null || value.isBlank()) {
            return null;
        }
        String trimmed = value.trim();
        if (trimmed.chars().allMatch(Character::isDigit)) {
            try {
                return Duration.ofSeconds(Long.parseLong(trimmed));
            } catch (NumberFormatException e) {
                return null;
            }
        }
        try {
            Instant until = ZonedDateTime.parse(trimmed, DateTimeFormatter.RFC_1123_DATE_TIME)
                    .toInstant();
            Duration duration = Duration.between(clock.instant(), until);
            return duration.isNegative() ? Duration.ZERO : duration;
        } catch (DateTimeParseException e) {
            return null;
        }
    }

    private static boolean isTimeout(Throwable failure) {
        for (Throwable t = failure; t != null; t = t.getCause()) {
            if (t instanceof HttpTimeoutException || t instanceof SocketTimeoutException) {
                return true;
            }
        }
        return false;
    }

    private static boolean isMalformed(Throwable failure) {
        for (Throwable t = failure; t != null; t = t.getCause()) {
            if (t instanceof MalformedResponseException
                    || t instanceof UnknownContentTypeException
                    || t instanceof HttpMessageNotReadableException
                    || t instanceof JacksonException) {
                return true;
            }
        }
        return false;
    }

    /** 応答が想定した形式でない（必須の項目がない、配列の長さが合わない、時刻が読めない、本文が空など）。 */
    static final class MalformedResponseException extends RuntimeException {

        MalformedResponseException(String message) {
            super(message);
        }

        MalformedResponseException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
