package com.letsfishing.conditions;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.TestcontainersConfiguration;
import com.letsfishing.core.AppTime;
import com.letsfishing.core.Coordinates;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.convention.TestBean;

/**
 * conditions をアプリ全体として組み立てて確かめる（要件 1.1、1.7、7.1、7.7、8.2、8.4、10.4）。
 *
 * <p>Testcontainers の PostgreSQL 17 でアプリのコンテキストを丸ごと起動する。3 つの外部 API の接続先は設定値でループバックの HTTP サーバーに
 * 向け（要件 10.4）、実データの見本（{@code src/test/resources/conditions/}）を返す。設定の時間切れを付けた本番と同じ {@code RestClient}
 * を通すため、{@code MockRestServiceServer} ではなくローカルのサーバーを使う。外部のネットワークには出ない。
 *
 * <p>時計は見本の取得日時（2026-12-15 07:54、Asia/Tokyo）に固定し、テストの中で進める。
 */
@SpringBootTest
@Import(TestcontainersConfiguration.class)
class ConditionsApplicationIntegrationTest {

    private static final String WEATHER_PATH = "/v1/forecast";
    private static final String MARINE_PATH = "/v1/marine";
    private static final String TIDE_PATH = "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt";

    /** 見本の取得日時。 */
    private static final Instant FIXTURE_FETCHED_AT = Instant.parse("2026-12-14T22:54:00Z");

    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);

    /** 布良（MR）の近く。見本は、この座標を 0.01 度に丸めて取得したもの。 */
    private static final Coordinates MERA = new Coordinates(34.92, 139.83);

    private static final MutableClock CLOCK = new MutableClock(FIXTURE_FETCHED_AT, AppTime.ZONE);

    private static final FakeUpstream UPSTREAM = FakeUpstream.start();

    @TestBean(name = "clock")
    Clock clock;

    @Autowired
    MarineConditionsUseCase conditions;

    @Autowired
    JdbcTemplate jdbcTemplate;

    static Clock clock() {
        return CLOCK;
    }

    @DynamicPropertySource
    static void upstreamUrls(DynamicPropertyRegistry registry) {
        registry.add("letsfishing.conditions.weather-base-url", UPSTREAM::baseUrl);
        registry.add("letsfishing.conditions.marine-base-url", UPSTREAM::baseUrl);
        registry.add("letsfishing.conditions.jma-base-url", UPSTREAM::baseUrl);
    }

    @AfterAll
    static void stopUpstream() {
        UPSTREAM.stop();
    }

    @BeforeEach
    void reset() {
        jdbcTemplate.update("DELETE FROM forecast_cache");
        jdbcTemplate.update("DELETE FROM tide_table_cache");
        CLOCK.set(FIXTURE_FETCHED_AT);
        UPSTREAM.reset();
    }

    // --- 取得と組み立て（1.1、10.4） ---

    @Test
    void 外部APIから取得した気象と波と潮位を時間別と日別に並べて返す() {
        MarineConditions result = conditions.get(query());

        assertThat(result.schemaVersion()).isEqualTo(MarineConditions.SCHEMA_VERSION);
        assertThat(result.statuses().weather().state()).isEqualTo(SourceState.OK);
        assertThat(result.statuses().waves().state()).isEqualTo(SourceState.OK);
        assertThat(result.statuses().tide().state()).isEqualTo(SourceState.OK);
        assertThat(result.hourly()).hasSize(24).allSatisfy(hour -> {
            assertThat(hour.windSpeedMs()).isNotNull();
            assertThat(hour.waveHeightM()).isNotNull();
            assertThat(hour.tideCm()).isNotNull();
        });
        assertThat(result.hourly().getFirst().time()).isEqualTo(TODAY.atStartOfDay(AppTime.ZONE));
        assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
        assertThat(result.tide().selection()).isEqualTo(StationSelection.NEAREST);
        assertThat(result.tide().station()).isNotNull();
        assertThat(result.tide().station().code()).isEqualTo("MR");
        assertThat(result.daily()).singleElement().satisfies(day -> {
            assertThat(day.date()).isEqualTo(TODAY);
            assertThat(day.highTides()).isNotEmpty();
            assertThat(day.lowTides()).isNotEmpty();
            assertThat(day.sunrise()).isNotNull();
        });
        assertThat(result.attributions()).isNotEmpty();
        assertThat(UPSTREAM.counts()).containsExactlyInAnyOrderEntriesOf(requests(1, 1, 1));
    }

    // --- 外部の失敗（8.2、8.4） ---

    @Test
    void 一つの外部APIが失敗してもそのソースを欠損にして他のソースの値を返す() {
        UPSTREAM.respondWith(WEATHER_PATH, 500);

        MarineConditions result = conditions.get(query());

        assertThat(result.statuses().weather())
                .returns(SourceState.MISSING, SourceStatus::state)
                .returns(SourceProblem.UPSTREAM_ERROR, SourceStatus::problem);
        assertThat(result.statuses().waves().state()).isEqualTo(SourceState.OK);
        assertThat(result.statuses().tide().state()).isEqualTo(SourceState.OK);
        assertThat(result.hourly()).hasSize(24).allSatisfy(hour -> {
            assertThat(hour.windSpeedMs()).isNull();
            assertThat(hour.waveHeightM()).isNotNull();
            assertThat(hour.tideCm()).isNotNull();
        });
    }

    @Test
    void すべての外部APIが失敗しても算出値と欠損の状態を返す() {
        UPSTREAM.respondWith(WEATHER_PATH, 500);
        UPSTREAM.respondWith(MARINE_PATH, 503);
        UPSTREAM.respondWith(TIDE_PATH, 500);

        MarineConditions result = conditions.get(query());

        assertThat(result.statuses().weather().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.statuses().waves().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.statuses().tide().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.hourly()).hasSize(24).allSatisfy(hour -> {
            assertThat(hour.windSpeedMs()).isNull();
            assertThat(hour.waveHeightM()).isNull();
            assertThat(hour.tideCm()).isNull();
        });
        assertThat(result.daily()).singleElement().satisfies(day -> {
            assertThat(day.sunrise()).isNotNull();
            assertThat(day.sunset()).isNotNull();
            assertThat(day.tidePhase()).isNotNull();
        });
    }

    // --- 保存結果の再利用（7.1、7.7） ---

    @Test
    void 二回目の要求は外部に問い合わせず保存した結果から返す() {
        MarineConditions first = conditions.get(query());

        CLOCK.advance(Duration.ofHours(1));
        MarineConditions second = conditions.get(query());

        assertThat(UPSTREAM.counts()).containsExactlyInAnyOrderEntriesOf(requests(1, 1, 1));
        assertThat(second.hourly()).isEqualTo(first.hourly());
        assertThat(second.daily()).isEqualTo(first.daily());
        assertThat(second.statuses()).isEqualTo(first.statuses());
        assertThat(second.tide()).isEqualTo(first.tide());
    }

    @Test
    void 保存期間を過ぎると予報だけを取り直し潮位表は年単位の保存結果を使う() {
        conditions.get(query());

        // 保存期間（既定 2 時間）を過ぎる
        CLOCK.advance(Duration.ofHours(2).plusMinutes(1));
        MarineConditions later = conditions.get(query());

        assertThat(UPSTREAM.counts()).containsExactlyInAnyOrderEntriesOf(requests(2, 2, 1));
        assertThat(later.statuses().weather().state()).isEqualTo(SourceState.OK);
        assertThat(later.statuses().waves().state()).isEqualTo(SourceState.OK);
        assertThat(later.statuses().tide().state()).isEqualTo(SourceState.OK);
    }

    private static ConditionsQuery query() {
        return new ConditionsQuery(MERA, TODAY, TODAY, null);
    }

    private static Map<String, Integer> requests(int weather, int marine, int tide) {
        return Map.of(WEATHER_PATH, weather, MARINE_PATH, marine, TIDE_PATH, tide);
    }

    /** テストの中で進められる時計。 */
    private static final class MutableClock extends Clock {

        private final ZoneId zone;
        private volatile Instant instant;

        MutableClock(Instant instant, ZoneId zone) {
            this.instant = instant;
            this.zone = zone;
        }

        void set(Instant newInstant) {
            instant = newInstant;
        }

        void advance(Duration duration) {
            instant = instant.plus(duration);
        }

        @Override
        public ZoneId getZone() {
            return zone;
        }

        @Override
        public Clock withZone(ZoneId newZone) {
            return newZone.equals(zone) ? this : Clock.fixed(instant, newZone);
        }

        @Override
        public Instant instant() {
            return instant;
        }
    }

    /** 3 つの外部 API の代わりに見本を返すループバックの HTTP サーバー。パスごとに要求の回数を数える。 */
    private static final class FakeUpstream {

        private final HttpServer server;
        private final ExecutorService executor;
        private final Map<String, AtomicInteger> counts = new ConcurrentHashMap<>();
        private final Map<String, Integer> failures = new ConcurrentHashMap<>();

        private FakeUpstream(HttpServer server, ExecutorService executor) {
            this.server = server;
            this.executor = executor;
        }

        static FakeUpstream start() {
            try {
                HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
                ExecutorService executor = Executors.newCachedThreadPool();
                server.setExecutor(executor);
                FakeUpstream upstream = new FakeUpstream(server, executor);
                upstream.serve(WEATHER_PATH, "open-meteo-forecast.json", "application/json");
                upstream.serve(MARINE_PATH, "open-meteo-marine.json", "application/json");
                upstream.serve(TIDE_PATH, "jma-tide-MR-2026.txt", "text/plain; charset=UTF-8");
                server.start();
                return upstream;
            } catch (IOException e) {
                throw new UncheckedIOException(e);
            }
        }

        String baseUrl() {
            return "http://" + server.getAddress().getHostString() + ":"
                    + server.getAddress().getPort();
        }

        void respondWith(String path, int status) {
            failures.put(path, status);
        }

        Map<String, Integer> counts() {
            Map<String, Integer> snapshot = new ConcurrentHashMap<>();
            counts.forEach((path, count) -> snapshot.put(path, count.get()));
            return snapshot;
        }

        void reset() {
            counts.clear();
            failures.clear();
        }

        void stop() {
            server.stop(0);
            executor.shutdownNow();
        }

        private void serve(String path, String fixture, String contentType) {
            byte[] body = fixture(fixture);
            server.createContext(path, exchange -> respond(exchange, path, body, contentType));
        }

        private void respond(HttpExchange exchange, String path, byte[] body, String contentType) throws IOException {
            try (exchange) {
                counts.computeIfAbsent(path, key -> new AtomicInteger()).incrementAndGet();
                Integer failure = failures.get(path);
                if (failure != null) {
                    exchange.sendResponseHeaders(failure, -1);
                    return;
                }
                exchange.getResponseHeaders().add("Content-Type", contentType);
                exchange.sendResponseHeaders(200, body.length);
                try (OutputStream out = exchange.getResponseBody()) {
                    out.write(body);
                }
            }
        }

        private static byte[] fixture(String name) {
            try (InputStream in = FakeUpstream.class.getResourceAsStream("/conditions/" + name)) {
                if (in == null) {
                    throw new IllegalStateException("fixture not found: " + name);
                }
                return in.readAllBytes();
            } catch (IOException e) {
                throw new UncheckedIOException(e);
            }
        }
    }
}
