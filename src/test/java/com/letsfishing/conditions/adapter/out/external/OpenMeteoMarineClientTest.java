package com.letsfishing.conditions.adapter.out.external;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.queryParam;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.queryParamCount;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withException;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withTooManyRequests;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.application.FetchResult;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.core.Coordinates;
import java.io.IOException;
import java.io.InputStream;
import java.net.ConnectException;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.List;
import org.hamcrest.Matchers;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 海洋予報のクライアントを {@link MockRestServiceServer} と実データの見本で確かめる（要件 3.1、3.2、3.4、8.5）。ネットワークには出ない。
 *
 * <p>失敗の分類そのもの（{@link ExternalFailures}）の細かな場合分けは {@link OpenMeteoWeatherClientTest} で確かめている。ここでは海洋予報のクライアントが同じ分類を通ることを確かめる。
 */
class OpenMeteoMarineClientTest {

    private static final String BASE_URL = "https://marine.test";
    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Instant NOW = Instant.parse("2026-12-14T22:54:00Z");
    private static final Clock CLOCK = Clock.fixed(NOW, TOKYO);
    private static final Coordinates LOCATION = new Coordinates(34.92, 139.83);
    private static final LocalDate START = LocalDate.of(2026, 12, 15);
    private static final LocalDate END = LocalDate.of(2026, 12, 18);

    private MockRestServiceServer server;
    private OpenMeteoMarineClient client;
    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        client = new OpenMeteoMarineClient(builder.build(), BASE_URL, Duration.ofSeconds(10), CLOCK);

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
    void 波とうねりと海面高度を1回の呼び出しで時間帯と期間を指定して要求する() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL + "/v1/marine?")))
                .andExpect(method(HttpMethod.GET))
                .andExpect(queryParam("latitude", "34.92"))
                .andExpect(queryParam("longitude", "139.83"))
                .andExpect(queryParam(
                        "hourly",
                        "wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,"
                                + "swell_wave_period,sea_level_height_msl"))
                .andExpect(queryParam("timezone", "Asia/Tokyo"))
                .andExpect(queryParam("start_date", "2026-12-15"))
                .andExpect(queryParam("end_date", "2026-12-18"))
                .andExpect(queryParamCount(6))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        client.fetch(LOCATION, START, END);

        server.verify();
    }

    @Test
    void 見本の応答を格子点の座標と時刻ごとの系列に変える() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        FetchResult<MarineSeries> result = client.fetch(LOCATION, START, END);

        assertThat(result).isInstanceOf(FetchResult.Fetched.class);
        FetchResult.Fetched<MarineSeries> fetched = (FetchResult.Fetched<MarineSeries>) result;
        assertThat(fetched.fetchedAt()).isEqualTo(ZonedDateTime.ofInstant(NOW, TOKYO));
        MarineSeries series = fetched.value();
        // 指定座標ではなく、応答が示す格子点（research.md「確かめた結果（タスク 1.3）」）
        assertThat(series.gridPoint()).isEqualTo(new Coordinates(34.958336, 139.79167));

        List<MarineSeries.Hour> hours = series.hours();
        assertThat(hours).hasSize(96);
        assertThat(hours.getFirst().time()).isEqualTo(LocalDateTime.of(2026, 12, 15, 0, 0));
        assertThat(hours.getLast().time()).isEqualTo(LocalDateTime.of(2026, 12, 18, 23, 0));

        JsonNode hourly = readTree(fixture()).get("hourly");
        for (int i : new int[] {0, 47, 95}) {
            MarineSeries.Hour hour = hours.get(i);
            assertThat(hour.waveHeightM())
                    .isEqualTo(hourly.get("wave_height").get(i).asDouble());
            assertThat(hour.waveDirectionDeg())
                    .isEqualTo(hourly.get("wave_direction").get(i).asDouble());
            assertThat(hour.wavePeriodS())
                    .isEqualTo(hourly.get("wave_period").get(i).asDouble());
            assertThat(hour.swellWaveHeightM())
                    .isEqualTo(hourly.get("swell_wave_height").get(i).asDouble());
            assertThat(hour.swellWaveDirectionDeg())
                    .isEqualTo(hourly.get("swell_wave_direction").get(i).asDouble());
            assertThat(hour.swellWavePeriodS())
                    .isEqualTo(hourly.get("swell_wave_period").get(i).asDouble());
            assertThat(hour.seaLevelHeightMslM())
                    .isEqualTo(hourly.get("sea_level_height_msl").get(i).asDouble());
        }
    }

    @Test
    void 値なしは0や番兵値にせずnullのまま保つ() {
        respondJson("""
                {"latitude":34.958336,"longitude":139.79167,"hourly":{
                  "time":["2026-12-15T00:00","2026-12-15T01:00"],
                  "wave_height":[null,1.5],
                  "wave_direction":[90,null],
                  "wave_period":[6.9,null],
                  "swell_wave_height":[null,0.8],
                  "swell_wave_direction":[120,null],
                  "swell_wave_period":[null,7.3],
                  "sea_level_height_msl":[-0.33,null]}}
                """);

        List<MarineSeries.Hour> hours =
                fetchedSeries(client.fetch(LOCATION, START, END)).hours();

        assertThat(hours.get(0))
                .isEqualTo(new MarineSeries.Hour(
                        LocalDateTime.of(2026, 12, 15, 0, 0), null, 90.0, 6.9, null, 120.0, null, -0.33));
        assertThat(hours.get(1))
                .isEqualTo(new MarineSeries.Hour(
                        LocalDateTime.of(2026, 12, 15, 1, 0), 1.5, null, null, 0.8, null, 7.3, null));
    }

    @Test
    void 全時刻が値なしの応答も取得できたものとして格子点と全項目nullの系列にする() {
        // 陸の格子点などで海洋予報が値を返さない場合。要件 3.4 に従い「値なし」として返し、問題（MISSING）にはしない
        respondJson("""
                {"latitude":35.0,"longitude":139.75,"hourly":{
                  "time":["2026-12-15T00:00","2026-12-15T01:00"],
                  "wave_height":[null,null],
                  "wave_direction":[null,null],
                  "wave_period":[null,null],
                  "swell_wave_height":[null,null],
                  "swell_wave_direction":[null,null],
                  "swell_wave_period":[null,null],
                  "sea_level_height_msl":[null,null]}}
                """);

        FetchResult<MarineSeries> result = client.fetch(LOCATION, START, END);

        MarineSeries series = fetchedSeries(result);
        assertThat(series.gridPoint()).isEqualTo(new Coordinates(35.0, 139.75));
        assertThat(series.hours())
                .containsExactly(
                        new MarineSeries.Hour(
                                LocalDateTime.of(2026, 12, 15, 0, 0), null, null, null, null, null, null, null),
                        new MarineSeries.Hour(
                                LocalDateTime.of(2026, 12, 15, 1, 0), null, null, null, null, null, null, null));
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.INFO);
            assertThat(event.getFormattedMessage()).contains("count=2");
        });
    }

    @Test
    void 成功はINFOで件数を出しWARNは出さない() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        client.fetch(LOCATION, START, END);

        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.INFO);
            assertThat(event.getFormattedMessage())
                    .contains("source=open-meteo-marine")
                    .contains("count=96")
                    .contains("elapsedMs=");
        });
    }

    @Test
    void サーバーの障害5xxはUPSTREAM_ERRORになりWARNを1回出す() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withServerError());

        FetchResult<MarineSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.UPSTREAM_ERROR, null);
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("source=open-meteo-marine")
                    .contains("reason=UPSTREAM_ERROR")
                    .contains("status=500")
                    .contains("elapsedMs=")
                    .contains("latitude=34.92")
                    .contains("longitude=139.83")
                    .contains("startDate=2026-12-15")
                    .contains("endDate=2026-12-18");
        });
    }

    @Test
    void 利用上限429はRATE_LIMITEDになりRetry_Afterを渡す() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withTooManyRequests(60));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.RATE_LIMITED, Duration.ofSeconds(60));
    }

    @Test
    void 時間切れはTIMEOUTになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withException(new HttpTimeoutException("request timed out")));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.TIMEOUT, null);
    }

    @Test
    void 接続の失敗はUPSTREAM_ERRORになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withException(new ConnectException("Connection refused")));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.UPSTREAM_ERROR, null);
    }

    @Test
    void 壊れたJSONはMALFORMED_RESPONSEになりWARNを1回出す() {
        respondJson("{\"latitude\":34.9,\"hourly\":{\"time\":[");

        FetchResult<MarineSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.MALFORMED_RESPONSE, null);
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("source=open-meteo-marine")
                    .contains("reason=MALFORMED_RESPONSE")
                    .contains("status=200");
        });
    }

    @Test
    void 格子点の座標がなければMALFORMED_RESPONSEになる() {
        respondJson(oneHour("\"longitude\":139.79167"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson(oneHour("\"latitude\":34.958336"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson(oneHour("\"latitude\":null,\"longitude\":139.79167"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 格子点の座標が地球上の範囲外ならMALFORMED_RESPONSEになる() {
        respondJson(oneHour("\"latitude\":91.0,\"longitude\":139.79167"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson(oneHour("\"latitude\":34.958336,\"longitude\":-181.0"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 配列の長さが時刻と合わなければMALFORMED_RESPONSEになる() {
        respondJson("""
                {"latitude":34.958336,"longitude":139.79167,"hourly":{
                  "time":["2026-12-15T00:00","2026-12-15T01:00"],
                  "wave_height":[1.6,1.7],
                  "wave_direction":[90,91],
                  "wave_period":[6.9,7.0],
                  "swell_wave_height":[0.8,0.9],
                  "swell_wave_direction":[120,121],
                  "swell_wave_period":[7.2,7.3],
                  "sea_level_height_msl":[-0.33]}}
                """);

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 変数の配列かhourlyがなければMALFORMED_RESPONSEになる() {
        respondJson("""
                {"latitude":34.958336,"longitude":139.79167,"hourly":{
                  "time":["2026-12-15T00:00"],
                  "wave_height":[1.6],
                  "wave_direction":[90],
                  "wave_period":[6.9],
                  "swell_wave_height":[0.8],
                  "swell_wave_direction":[120],
                  "swell_wave_period":[7.2]}}
                """);
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson("{\"latitude\":34.958336,\"longitude\":139.79167}");
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 時刻が読めないか昇順でなければMALFORMED_RESPONSEになる() {
        respondJson(oneHourWithTime("2026-12-15 00:00"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson("""
                {"latitude":34.958336,"longitude":139.79167,"hourly":{
                  "time":["2026-12-15T01:00","2026-12-15T00:00"],
                  "wave_height":[1.6,1.7],
                  "wave_direction":[90,91],
                  "wave_period":[6.9,7.0],
                  "swell_wave_height":[0.8,0.9],
                  "swell_wave_direction":[120,121],
                  "swell_wave_period":[7.2,7.3],
                  "sea_level_height_msl":[-0.33,-0.41]}}
                """);
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    private void respondJson(String body) {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
    }

    /** 1 時間分の正しい hourly と、指定した最上位の項目（格子点の座標）を持つ応答。 */
    private static String oneHour(String topLevel) {
        return """
                {%s,"hourly":{
                  "time":["2026-12-15T00:00"],
                  "wave_height":[1.6],
                  "wave_direction":[90],
                  "wave_period":[6.9],
                  "swell_wave_height":[0.8],
                  "swell_wave_direction":[120],
                  "swell_wave_period":[7.2],
                  "sea_level_height_msl":[-0.33]}}
                """.formatted(topLevel);
    }

    private static String oneHourWithTime(String time) {
        return """
                {"latitude":34.958336,"longitude":139.79167,"hourly":{
                  "time":["%s"],
                  "wave_height":[1.6],
                  "wave_direction":[90],
                  "wave_period":[6.9],
                  "swell_wave_height":[0.8],
                  "swell_wave_direction":[120],
                  "swell_wave_period":[7.2],
                  "sea_level_height_msl":[-0.33]}}
                """.formatted(time);
    }

    private static MarineSeries fetchedSeries(FetchResult<MarineSeries> result) {
        assertThat(result).isInstanceOf(FetchResult.Fetched.class);
        return ((FetchResult.Fetched<MarineSeries>) result).value();
    }

    private static void assertFailed(FetchResult<MarineSeries> result, SourceProblem reason, Duration retryAfter) {
        assertThat(result).isEqualTo(new FetchResult.Failed<MarineSeries>(reason, retryAfter));
    }

    private static JsonNode readTree(String json) {
        return JsonMapper.builder().build().readTree(json);
    }

    private static String fixture() {
        try (InputStream in = OpenMeteoMarineClientTest.class
                .getClassLoader()
                .getResourceAsStream("conditions/open-meteo-marine.json")) {
            assertThat(in).isNotNull();
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
