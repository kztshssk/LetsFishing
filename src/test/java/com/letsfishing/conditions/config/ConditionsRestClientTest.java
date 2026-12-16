package com.letsfishing.conditions.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.adapter.out.external.OpenMeteoWeatherClient;
import com.letsfishing.conditions.application.FetchResult;
import com.letsfishing.conditions.application.ForecastCache;
import com.letsfishing.conditions.application.TideStationRepository;
import com.letsfishing.conditions.application.TideTableCache;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/**
 * 外部 API 用の {@link RestClient} が、設定の時間切れで打ち切ることを確かめる（要件 8.3）。
 *
 * <p>{@code MockRestServiceServer} は要求の工場を差し替えるため時間切れを試せない。ここではループバックの HTTP サーバーで、
 * 応答の開始が遅い場合と、本文の途中で止まる場合のそれぞれで、時間切れの値の範囲で打ち切ることを確かめる。外部のネットワークには出ない。
 */
class ConditionsRestClientTest {

    private static final Duration TIMEOUT = Duration.ofMillis(500);

    /** サーバーが止まる時間。時間切れより十分長くする。 */
    private static final long STALL_MILLIS = 5_000;

    /** 打ち切りまでの許容の上限（時間切れ + ゆとり）。接続と読み取りの時間切れが積み重なれば超える。 */
    private static final Duration UPPER_BOUND = Duration.ofMillis(2_000);

    private HttpServer server;
    private ExecutorService executor;
    private String baseUrl;

    @BeforeEach
    void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        executor = Executors.newCachedThreadPool();
        server.setExecutor(executor);
        server.createContext("/slow-headers", exchange -> {
            sleep();
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        server.createContext("/slow-body", exchange -> {
            byte[] head = "{\"hourly\":{\"time\":[".getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, 0);
            try (OutputStream body = exchange.getResponseBody()) {
                body.write(head);
                body.flush();
                sleep();
                body.write("]}}".getBytes(StandardCharsets.UTF_8));
            } catch (IOException e) {
                // クライアントが打ち切った
            }
        });
        server.createContext("/v1/forecast", exchange -> {
            byte[] head = "{\"hourly\":{\"time\":[\"2026-12-15T00:00\"".getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, 0);
            try (OutputStream body = exchange.getResponseBody()) {
                body.write(head);
                body.flush();
                sleep();
            } catch (IOException e) {
                // クライアントが打ち切った
            }
        });
        server.start();
        baseUrl = "http://" + server.getAddress().getHostString() + ":"
                + server.getAddress().getPort();
    }

    @AfterEach
    void stopServer() {
        server.stop(0);
        executor.shutdownNow();
    }

    @Test
    void 組み立てのクラスが外部API用のRestClientを用意する() {
        new ApplicationContextRunner()
                .withUserConfiguration(ConditionsConfig.class)
                .withBean(Clock.class, Clock::systemUTC)
                .withBean(ForecastCache.class, () -> mock(ForecastCache.class))
                .withBean(TideTableCache.class, () -> mock(TideTableCache.class))
                .withBean(TideStationRepository.class, () -> mock(TideStationRepository.class))
                .run(context -> assertThat(context).hasSingleBean(RestClient.class));
    }

    @Test
    void 応答の開始が遅ければ時間切れで打ち切る() {
        RestClient client = ConditionsConfig.externalRestClient(TIMEOUT);

        long start = System.nanoTime();
        assertThatThrownBy(() ->
                        client.get().uri(baseUrl + "/slow-headers").retrieve().toBodilessEntity())
                .isInstanceOf(RestClientException.class)
                .hasRootCauseInstanceOf(java.net.http.HttpTimeoutException.class);
        Duration elapsed = Duration.ofNanos(System.nanoTime() - start);

        assertThat(elapsed).isGreaterThanOrEqualTo(TIMEOUT).isLessThan(UPPER_BOUND);
    }

    @Test
    void 本文の受け取りの途中で止まっても時間切れで打ち切る() {
        RestClient client = ConditionsConfig.externalRestClient(TIMEOUT);

        long start = System.nanoTime();
        assertThatThrownBy(() ->
                        client.get().uri(baseUrl + "/slow-body").retrieve().body(String.class))
                .isInstanceOf(RestClientException.class);
        Duration elapsed = Duration.ofNanos(System.nanoTime() - start);

        assertThat(elapsed).isGreaterThanOrEqualTo(TIMEOUT).isLessThan(UPPER_BOUND);
    }

    @Test
    void 本文の途中で止まった気象予報の取得はTIMEOUTになる() {
        OpenMeteoWeatherClient client = new OpenMeteoWeatherClient(
                ConditionsConfig.externalRestClient(TIMEOUT), baseUrl, TIMEOUT, Clock.systemUTC());

        long start = System.nanoTime();
        FetchResult<WeatherSeries> result =
                client.fetch(new Coordinates(34.92, 139.83), LocalDate.of(2026, 12, 15), LocalDate.of(2026, 12, 18));
        Duration elapsed = Duration.ofNanos(System.nanoTime() - start);

        assertThat(result).isEqualTo(new FetchResult.Failed<WeatherSeries>(SourceProblem.TIMEOUT, null));
        assertThat(elapsed).isLessThan(UPPER_BOUND);
    }

    private static void sleep() {
        try {
            Thread.sleep(STALL_MILLIS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
