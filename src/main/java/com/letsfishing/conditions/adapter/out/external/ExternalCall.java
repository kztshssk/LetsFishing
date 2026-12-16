package com.letsfishing.conditions.adapter.out.external;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.adapter.out.external.ExternalFailures.Failure;
import com.letsfishing.conditions.adapter.out.external.ExternalFailures.MalformedResponseException;
import com.letsfishing.conditions.application.FetchResult;
import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.time.ZonedDateTime;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.function.IntFunction;
import java.util.function.ToIntFunction;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/**
 * 外部 API への 1 回の GET。成功も失敗も値（{@link FetchResult}）で返し、ログをここで 1 回だけ出す（error-handling.md「ログ」）。
 *
 * <ul>
 *   <li>成功: INFO（ソース名、件数、かかった時間、座標と期間）
 *   <li>想定内のステータス（潮位表の 404 = 掲載なし）: INFO（ソース名、HTTP ステータス、かかった時間、対象）。本文は読まない
 *   <li>失敗: WARN（ソース名、理由、HTTP ステータス、かかった時間、座標と期間）。応答の本文は出さない
 * </ul>
 *
 * <p>リトライはしない（ADR-0009）。想定外の例外（バグ）は捕まえずにそのまま上げる。3 つの外部 API のクライアントで共有する。
 */
final class ExternalCall {

    private static final Logger log = LoggerFactory.getLogger(ExternalCall.class);

    private final RestClient restClient;
    private final String source;
    private final Duration timeout;
    private final Clock clock;

    /**
     * @param restClient 時間切れを付けた RestClient（{@code ConditionsConfig}）
     * @param source ログに出すソース名
     * @param timeout 設定の時間切れ（本文の途中での打ち切りの判定に使う）
     * @param clock 取得時刻と {@code Retry-After} の基準
     */
    ExternalCall(RestClient restClient, String source, Duration timeout, Clock clock) {
        this.restClient = Objects.requireNonNull(restClient, "restClient must not be null");
        this.source = Objects.requireNonNull(source, "source must not be null");
        this.timeout = Objects.requireNonNull(timeout, "timeout must not be null");
        this.clock = Objects.requireNonNull(clock, "clock must not be null");
    }

    /**
     * GET で取得し、応答の本文を値に変える。2xx 以外のステータスはすべて失敗にする。
     *
     * @param uri 要求の URI
     * @param bodyType 本文を受ける型
     * @param mapper 本文を値に変える。形式の誤りは {@link MalformedResponseException} で知らせる
     * @param count 成功のログに出す件数
     * @param target ログに出す対象（座標と期間など）
     * @return 取得できた値、またはできなかった理由
     */
    <B, T> FetchResult<T> get(
            URI uri, Class<B> bodyType, Function<B, T> mapper, ToIntFunction<T> count, String target) {
        return get(uri, bodyType, mapper, count, target, status -> null);
    }

    /**
     * GET で取得し、応答の本文を値に変える。2xx 以外でも想定内のステータス（潮位表の 404 = 掲載なしなど）は
     * {@code expectedStatus} で値に変え、本文を読まずに INFO を 1 回出す。
     *
     * @param uri 要求の URI
     * @param bodyType 本文を受ける型
     * @param mapper 本文を値に変える。形式の誤りは {@link MalformedResponseException} で知らせる
     * @param count 成功のログに出す件数
     * @param target ログに出す対象（座標と期間など）
     * @param expectedStatus 2xx 以外のステータスを値に変える。想定外のステータスなら null（失敗として分類する）
     * @return 取得できた値（想定内のステータスの値を含む）、またはできなかった理由
     */
    <B, T> FetchResult<T> get(
            URI uri,
            Class<B> bodyType,
            Function<B, T> mapper,
            ToIntFunction<T> count,
            String target,
            IntFunction<@Nullable T> expectedStatus) {
        long start = System.nanoTime();
        AtomicReference<@Nullable Integer> status = new AtomicReference<>();
        try {
            Outcome<B, T> outcome = restClient.get().uri(uri).exchange((request, response) -> {
                int code = response.getStatusCode().value();
                status.set(code);
                if (!response.getStatusCode().is2xxSuccessful()) {
                    T expected = expectedStatus.apply(code);
                    if (expected != null) {
                        return new Outcome<B, T>(null, expected, null);
                    }
                    return new Outcome<B, T>(null, null, ExternalFailures.ofStatus(code, response.getHeaders(), clock));
                }
                return new Outcome<B, T>(response.bodyTo(bodyType), null, null);
            });
            if (outcome.failure() != null) {
                return failed(outcome.failure(), status.get(), start, target, "HTTP status");
            }
            T expected = outcome.expected();
            if (expected != null) {
                log.info(
                        "External source answered with expected status: source={} status={} elapsedMs={} {}",
                        source,
                        status.get(),
                        elapsedMillis(start),
                        target);
                return new FetchResult.Fetched<>(expected, ZonedDateTime.now(clock));
            }
            B body = outcome.body();
            if (body == null) {
                throw new MalformedResponseException("response body is empty");
            }
            T value = mapper.apply(body);
            log.info(
                    "External source fetched: source={} count={} elapsedMs={} {}",
                    source,
                    count.applyAsInt(value),
                    elapsedMillis(start),
                    target);
            return new FetchResult.Fetched<>(value, ZonedDateTime.now(clock));
        } catch (RestClientException | MalformedResponseException e) {
            Failure failure = ExternalFailures.ofException(e, Duration.ofNanos(System.nanoTime() - start), timeout);
            return failed(failure, status.get(), start, target, detail(e));
        }
    }

    private <T> FetchResult<T> failed(
            Failure failure, @Nullable Integer status, long start, String target, String detail) {
        SourceProblem reason = failure.problem();
        log.warn(
                "External source failed: source={} reason={} status={} elapsedMs={} {} detail={}",
                source,
                reason,
                status == null ? "-" : status,
                elapsedMillis(start),
                target,
                detail);
        return new FetchResult.Failed<>(reason, failure.retryAfter());
    }

    /** 例外の種類だけを出す（ステータスの例外のメッセージには応答の本文が入りうるため）。形式の誤りは自前の説明を出す。 */
    private static String detail(Exception e) {
        if (e instanceof MalformedResponseException) {
            return e.getMessage();
        }
        Throwable root = e;
        while (root.getCause() != null && root.getCause() != root) {
            root = root.getCause();
        }
        return root == e
                ? e.getClass().getSimpleName()
                : e.getClass().getSimpleName() + " caused by " + root.getClass().getSimpleName();
    }

    private static long elapsedMillis(long start) {
        return Duration.ofNanos(System.nanoTime() - start).toMillis();
    }

    /** 応答の本文、想定内のステータスの値、またはステータスでの失敗のどれか 1 つ。 */
    private record Outcome<B, T>(
            @Nullable B body,
            @Nullable T expected,
            @Nullable Failure failure) {}
}
