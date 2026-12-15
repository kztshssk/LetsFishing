package com.letsfishing.conditions.adapter.out.external;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withException;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withResourceNotFound;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withTooManyRequests;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.application.TideTableFetcher.TideTableFetch;
import java.io.IOException;
import java.io.InputStream;
import java.net.ConnectException;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

/**
 * 気象庁の潮位表のクライアントを {@link MockRestServiceServer} と実データの見本で確かめる（要件 4.4、8.5）。ネットワークには出ない。
 *
 * <p>本文の解析（形式の誤り）は {@code TideTableSource} の責務なので、ここでは本文をそのまま受け取ることだけを確かめる。
 * 失敗の分類そのものの細かな場合分けは {@link OpenMeteoWeatherClientTest} で確かめている。
 */
class JmaTideTableClientTest {

    private static final String BASE_URL = "https://jma.test";
    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Instant NOW = Instant.parse("2026-12-14T22:54:00Z");
    private static final Clock CLOCK = Clock.fixed(NOW, TOKYO);
    private static final MediaType TEXT_UTF8 = MediaType.parseMediaType("text/plain; charset=UTF-8");

    private MockRestServiceServer server;
    private JmaTideTableClient client;
    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        client = new JmaTideTableClient(builder.build(), BASE_URL, Duration.ofSeconds(10), CLOCK);

        logger = (Logger) LoggerFactory.getLogger(ExternalCall.class);
        logs = new ListAppender<>();
        logs.start();
        logger.addAppender(logs);
        logger.setLevel(Level.INFO);
    }

    @AfterEach
    void tearDown() {
        logger.detachAppender(logs);
        logger.setLevel(null);
    }

    @Test
    void 年と地点記号の潮位表のテキストを要求する() {
        // research.md「確かめた結果（タスク 1.3）」の取得 URL と同じ形
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andExpect(method(HttpMethod.GET))
                .andRespond(withSuccess(fixture(), TEXT_UTF8));

        client.fetch("MR", 2026);

        server.verify();
    }

    @Test
    void 本文200は見本のテキストをそのまま取得時刻とともに返す() {
        String text = fixture();
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withSuccess(text, TEXT_UTF8));

        TideTableFetch result = client.fetch("MR", 2026);

        assertThat(result).isEqualTo(new TideTableFetch.Found(text, ZonedDateTime.ofInstant(NOW, TOKYO)));
    }

    @Test
    void 成功はINFOで行数を出しWARNは出さない() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withSuccess(fixture(), TEXT_UTF8));

        client.fetch("MR", 2026);

        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.INFO);
            assertThat(event.getFormattedMessage())
                    .contains("source=jma-tide")
                    .contains("count=7")
                    .contains("elapsedMs=")
                    .contains("stationCode=MR")
                    .contains("year=2026")
                    .doesNotContain("MR 746");
        });
    }

    @Test
    void 掲載なし404はNotPublishedになりINFOを1回だけ出す() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2027/MR.txt"))
                .andRespond(withResourceNotFound().body("<html>Not Found secret-body</html>"));

        TideTableFetch result = client.fetch("MR", 2027);

        assertThat(result).isEqualTo(new TideTableFetch.NotPublished());
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.INFO);
            assertThat(event.getFormattedMessage())
                    .contains("source=jma-tide")
                    .contains("status=404")
                    .contains("elapsedMs=")
                    .contains("stationCode=MR")
                    .contains("year=2027")
                    .doesNotContain("secret-body");
        });
    }

    @Test
    void サーバーの障害5xxはFailedのUPSTREAM_ERRORになりWARNを1回出す() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withServerError().body("secret-body"));

        TideTableFetch result = client.fetch("MR", 2026);

        assertThat(result).isEqualTo(new TideTableFetch.Failed(SourceProblem.UPSTREAM_ERROR));
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("source=jma-tide")
                    .contains("reason=UPSTREAM_ERROR")
                    .contains("status=500")
                    .contains("stationCode=MR")
                    .contains("year=2026")
                    .doesNotContain("secret-body");
        });
    }

    @Test
    void 掲載なし以外の4xxはFailedのUPSTREAM_ERRORになる() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withStatus(HttpStatus.FORBIDDEN));

        assertThat(client.fetch("MR", 2026)).isEqualTo(new TideTableFetch.Failed(SourceProblem.UPSTREAM_ERROR));
    }

    @Test
    void 利用上限429はFailedのRATE_LIMITEDになる() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withTooManyRequests(60));

        assertThat(client.fetch("MR", 2026)).isEqualTo(new TideTableFetch.Failed(SourceProblem.RATE_LIMITED));
    }

    @Test
    void 時間切れはFailedのTIMEOUTになる() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withException(new HttpTimeoutException("request timed out")));

        assertThat(client.fetch("MR", 2026)).isEqualTo(new TideTableFetch.Failed(SourceProblem.TIMEOUT));
    }

    @Test
    void 接続の失敗はFailedのUPSTREAM_ERRORになる() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withException(new ConnectException("Connection refused")));

        assertThat(client.fetch("MR", 2026)).isEqualTo(new TideTableFetch.Failed(SourceProblem.UPSTREAM_ERROR));
    }

    @Test
    void 本文が空ならFailedのMALFORMED_RESPONSEになる() {
        server.expect(requestTo(BASE_URL + "/kaiyou/data/db/tide/suisan/txt/2026/MR.txt"))
                .andRespond(withSuccess());

        assertThat(client.fetch("MR", 2026)).isEqualTo(new TideTableFetch.Failed(SourceProblem.MALFORMED_RESPONSE));
    }

    private static String fixture() {
        try (InputStream in =
                JmaTideTableClientTest.class.getClassLoader().getResourceAsStream("conditions/jma-tide-MR-2026.txt")) {
            assertThat(in).isNotNull();
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
