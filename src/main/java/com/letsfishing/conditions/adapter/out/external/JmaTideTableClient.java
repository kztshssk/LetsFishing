package com.letsfishing.conditions.adapter.out.external;

import com.letsfishing.conditions.application.FetchResult;
import com.letsfishing.conditions.application.TideTableFetcher;
import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.springframework.http.HttpStatus;
import org.springframework.web.client.RestClient;
import org.springframework.web.util.UriComponentsBuilder;

/**
 * 気象庁の潮位表のテキストの取得（{@link TideTableFetcher} の実装）。1 地点・1 年分の固定長テキストを取る（要件 4.4）。
 *
 * <ul>
 *   <li>200 → 本文をそのまま {@link TideTableFetch.Found}（解析と形式の誤りの判定は {@code TideTableSource} の責務）
 *   <li>404 → 掲載なし {@link TideTableFetch.NotPublished}（想定内なので INFO を 1 回）
 *   <li>それ以外（429、その他の 4xx・5xx、時間切れ、接続の失敗、空の本文）→ {@link TideTableFetch.Failed}（WARN を 1 回、要件 8.5）
 * </ul>
 *
 * <p>失敗は例外にせず値で返す（要件 8.2）。接続先は設定値で差し替えられる（要件 10.4）。本文は ASCII だけ（research.md「確かめた結果（タスク 1.3）」）。
 */
public class JmaTideTableClient implements TideTableFetcher {

    /** ログに出すソース名。 */
    static final String SOURCE = "jma-tide";

    private final String baseUrl;
    private final ExternalCall call;

    /**
     * @param restClient 時間切れを付けた外部 API 用の RestClient（{@code ConditionsConfig}）
     * @param baseUrl 接続先（{@code letsfishing.conditions.jma-base-url}）
     * @param timeout 接続と読み取りの時間切れ（{@code letsfishing.conditions.http-timeout}）
     * @param clock 取得時刻の基準
     */
    public JmaTideTableClient(RestClient restClient, String baseUrl, Duration timeout, Clock clock) {
        this.baseUrl = Objects.requireNonNull(baseUrl, "baseUrl must not be null");
        this.call = new ExternalCall(restClient, SOURCE, timeout, clock);
    }

    @Override
    public TideTableFetch fetch(String stationCode, int year) {
        Objects.requireNonNull(stationCode, "stationCode must not be null");
        URI uri = UriComponentsBuilder.fromUriString(baseUrl)
                .pathSegment(
                        "kaiyou", "data", "db", "tide", "suisan", "txt", Integer.toString(year), stationCode + ".txt")
                .encode()
                .build()
                .toUri();
        String target = "stationCode=" + stationCode + " year=" + year;
        FetchResult<Optional<String>> result = call.get(
                uri,
                String.class,
                Optional::of,
                text -> text.map(t -> (int) t.lines().count()).orElse(0),
                target,
                JmaTideTableClient::notPublished);
        return switch (result) {
            case FetchResult.Fetched<Optional<String>>(Optional<String> text, var fetchedAt) ->
                text.<TideTableFetch>map(t -> new TideTableFetch.Found(t, fetchedAt))
                        .orElseGet(TideTableFetch.NotPublished::new);
            // TideTableFetch.Failed は Retry-After を持たない（潮位表は地点・年ごとに 1 回の取得で、控える期間を使わない）
            case FetchResult.Failed<Optional<String>>(var reason, var _) -> new TideTableFetch.Failed(reason);
        };
    }

    /** 404 だけを掲載なし（空）にする。その他のステータスは null（失敗として分類する）。 */
    private static @Nullable Optional<String> notPublished(int status) {
        return status == HttpStatus.NOT_FOUND.value() ? Optional.empty() : null;
    }
}
