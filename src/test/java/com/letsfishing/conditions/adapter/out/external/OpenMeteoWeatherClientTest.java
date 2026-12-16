package com.letsfishing.conditions.adapter.out.external;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.queryParam;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.queryParamCount;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withException;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withRawStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withTooManyRequests;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.application.FetchResult;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.io.IOException;
import java.io.InputStream;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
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
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 気象予報のクライアントを {@link MockRestServiceServer} と実データの見本で確かめる（要件 2.1〜2.3、8.3、8.5、10.4）。ネットワークには出ない。
 */
class OpenMeteoWeatherClientTest {

    private static final String BASE_URL = "https://weather.test";
    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Instant NOW = Instant.parse("2026-12-14T22:54:00Z");
    private static final Clock CLOCK = Clock.fixed(NOW, TOKYO);
    private static final Coordinates LOCATION = new Coordinates(34.92, 139.83);
    private static final LocalDate START = LocalDate.of(2026, 12, 15);
    private static final LocalDate END = LocalDate.of(2026, 12, 18);

    private MockRestServiceServer server;
    private OpenMeteoWeatherClient client;
    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        client = new OpenMeteoWeatherClient(builder.build(), BASE_URL, Duration.ofSeconds(10), CLOCK);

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
    void 全変数を1回の呼び出しで単位と時間帯と期間を指定して要求する() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL + "/v1/forecast?")))
                .andExpect(method(HttpMethod.GET))
                .andExpect(queryParam("latitude", "34.92"))
                .andExpect(queryParam("longitude", "139.83"))
                .andExpect(queryParam(
                        "hourly", "wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code"))
                .andExpect(queryParam("wind_speed_unit", "ms"))
                .andExpect(queryParam("timezone", "Asia/Tokyo"))
                .andExpect(queryParam("start_date", "2026-12-15"))
                .andExpect(queryParam("end_date", "2026-12-18"))
                .andExpect(queryParamCount(7))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        client.fetch(LOCATION, START, END);

        server.verify();
    }

    @Test
    void 見本の応答を時刻ごとの系列に変える() throws IOException {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        assertThat(result).isInstanceOf(FetchResult.Fetched.class);
        FetchResult.Fetched<WeatherSeries> fetched = (FetchResult.Fetched<WeatherSeries>) result;
        assertThat(fetched.fetchedAt()).isEqualTo(ZonedDateTime.ofInstant(NOW, TOKYO));
        List<WeatherSeries.Hour> hours = fetched.value().hours();
        assertThat(hours).hasSize(96);
        assertThat(hours.getFirst().time()).isEqualTo(LocalDateTime.of(2026, 12, 15, 0, 0));
        assertThat(hours.getLast().time()).isEqualTo(LocalDateTime.of(2026, 12, 18, 23, 0));

        JsonNode hourly = JsonMapper.builder().build().readTree(fixture()).get("hourly");
        for (int i : new int[] {0, 47, 95}) {
            WeatherSeries.Hour hour = hours.get(i);
            assertThat(hour.windSpeedMs())
                    .isEqualTo(hourly.get("wind_speed_10m").get(i).asDouble());
            assertThat(hour.windDirectionDeg())
                    .isEqualTo(hourly.get("wind_direction_10m").get(i).asDouble());
            assertThat(hour.windGustMs())
                    .isEqualTo(hourly.get("wind_gusts_10m").get(i).asDouble());
            assertThat(hour.precipitationMm())
                    .isEqualTo(hourly.get("precipitation").get(i).asDouble());
            assertThat(hour.weatherCode())
                    .isEqualTo(hourly.get("weather_code").get(i).asInt());
        }
    }

    @Test
    void 値なしは0や番兵値にせずnullのまま保つ() {
        respondJson("""
                {"latitude":34.9,"longitude":139.8125,"hourly":{
                  "time":["2026-12-15T00:00","2026-12-15T01:00"],
                  "wind_speed_10m":[null,3.5],
                  "wind_direction_10m":[180,null],
                  "wind_gusts_10m":[null,null],
                  "precipitation":[0.0,null],
                  "weather_code":[null,3]}}
                """);

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        List<WeatherSeries.Hour> hours = fetchedHours(result);
        assertThat(hours.get(0))
                .isEqualTo(new WeatherSeries.Hour(LocalDateTime.of(2026, 12, 15, 0, 0), null, 180.0, null, 0.0, null));
        assertThat(hours.get(1))
                .isEqualTo(new WeatherSeries.Hour(LocalDateTime.of(2026, 12, 15, 1, 0), 3.5, null, null, null, 3));
    }

    @Test
    void 成功はINFOで件数を出しWARNは出さない() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(fixture(), MediaType.APPLICATION_JSON));

        client.fetch(LOCATION, START, END);

        assertThat(logs.list).hasSize(1);
        ILoggingEvent event = logs.list.getFirst();
        assertThat(event.getLevel()).isEqualTo(Level.INFO);
        assertThat(event.getFormattedMessage())
                .contains("source=open-meteo-forecast")
                .contains("count=96")
                .contains("elapsedMs=");
    }

    @Test
    void サーバーの障害5xxはUPSTREAM_ERRORになりWARNを1回出す() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withServerError());

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.UPSTREAM_ERROR, null);
        assertThat(logs.list).hasSize(1);
        ILoggingEvent event = logs.list.getFirst();
        assertThat(event.getLevel()).isEqualTo(Level.WARN);
        assertThat(event.getFormattedMessage())
                .contains("source=open-meteo-forecast")
                .contains("reason=UPSTREAM_ERROR")
                .contains("status=500")
                .contains("elapsedMs=")
                .contains("latitude=34.92")
                .contains("longitude=139.83")
                .contains("startDate=2026-12-15")
                .contains("endDate=2026-12-18");
    }

    @Test
    void 利用上限以外の4xxもUPSTREAM_ERRORになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withStatus(HttpStatus.BAD_REQUEST));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.UPSTREAM_ERROR, null);
    }

    @Test
    void 気象予報では404も掲載なしにせずUPSTREAM_ERRORになりWARNを1回出す() {
        // 404 を値に変えるのは潮位表のクライアントだけ（ExternalCall の既定は 2xx 以外をすべて失敗にする）
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withStatus(HttpStatus.NOT_FOUND));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.UPSTREAM_ERROR, null);
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains("status=404");
        });
    }

    @Test
    void 利用上限429はRATE_LIMITEDになりRetry_Afterの秒数を渡す() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withTooManyRequests(120));

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.RATE_LIMITED, Duration.ofSeconds(120));
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("reason=RATE_LIMITED")
                    .contains("status=429");
        });
    }

    @Test
    void 利用上限429のRetry_Afterが日時なら今からの時間を渡す() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withTooManyRequests().header("Retry-After", "Mon, 14 Dec 2026 23:04:00 GMT"));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.RATE_LIMITED, Duration.ofMinutes(10));
    }

    @Test
    void 利用上限429のRetry_Afterがないか読めなければnullにする() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL))).andRespond(withTooManyRequests());
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.RATE_LIMITED, null);

        server.reset();
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withTooManyRequests().header("Retry-After", "soon"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.RATE_LIMITED, null);
    }

    @Test
    void 過去の日時のRetry_Afterは0にする() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withTooManyRequests().header("Retry-After", "Mon, 14 Dec 2026 22:00:00 GMT"));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.RATE_LIMITED, Duration.ZERO);
    }

    @Test
    void JDKのHTTPクライアントの時間切れはTIMEOUTになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withException(new HttpTimeoutException("request timed out")));

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.TIMEOUT, null);
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains("reason=TIMEOUT").contains("status=-");
        });
    }

    @Test
    void ソケットの時間切れもTIMEOUTになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withException(new SocketTimeoutException("Read timed out")));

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
        respondJson("{\"hourly\":{\"time\":[\"2026-12-15T00:00\"");

        FetchResult<WeatherSeries> result = client.fetch(LOCATION, START, END);

        assertFailed(result, SourceProblem.MALFORMED_RESPONSE, null);
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("reason=MALFORMED_RESPONSE")
                    .contains("status=200");
        });
    }

    @Test
    void 配列の長さが時刻と合わなければMALFORMED_RESPONSEになる() {
        respondJson("""
                {"hourly":{
                  "time":["2026-12-15T00:00","2026-12-15T01:00"],
                  "wind_speed_10m":[1.0,2.0],
                  "wind_direction_10m":[180,190],
                  "wind_gusts_10m":[3.0],
                  "precipitation":[0.0,0.0],
                  "weather_code":[1,2]}}
                """);

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 変数の配列がなければMALFORMED_RESPONSEになる() {
        respondJson("""
                {"hourly":{
                  "time":["2026-12-15T00:00"],
                  "wind_speed_10m":[1.0],
                  "wind_direction_10m":[180],
                  "precipitation":[0.0],
                  "weather_code":[1]}}
                """);

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void hourlyがなければMALFORMED_RESPONSEになる() {
        respondJson("{\"latitude\":34.9,\"longitude\":139.8125}");

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 時刻が読めないか昇順でなければMALFORMED_RESPONSEになる() {
        respondJson(oneHourWithTime("2026-12-15 00:00"));
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);

        server.reset();
        respondJson("""
                {"hourly":{
                  "time":["2026-12-15T01:00","2026-12-15T00:00"],
                  "wind_speed_10m":[1.0,2.0],
                  "wind_direction_10m":[180,190],
                  "wind_gusts_10m":[3.0,4.0],
                  "precipitation":[0.0,0.0],
                  "weather_code":[1,2]}}
                """);
        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 時刻がnullならMALFORMED_RESPONSEになる() {
        respondJson("""
                {"hourly":{
                  "time":[null],
                  "wind_speed_10m":[1.0],
                  "wind_direction_10m":[180],
                  "wind_gusts_10m":[3.0],
                  "precipitation":[0.0],
                  "weather_code":[1]}}
                """);

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void 本文が空ならMALFORMED_RESPONSEになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withRawStatus(200).contentType(MediaType.APPLICATION_JSON));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    @Test
    void JSONでない本文はMALFORMED_RESPONSEになる() {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess("<html>maintenance</html>", MediaType.TEXT_HTML));

        assertFailed(client.fetch(LOCATION, START, END), SourceProblem.MALFORMED_RESPONSE, null);
    }

    private void respondJson(String body) {
        server.expect(requestTo(Matchers.startsWith(BASE_URL)))
                .andRespond(withSuccess(body, MediaType.APPLICATION_JSON));
    }

    private static String oneHourWithTime(String time) {
        return """
                {"hourly":{
                  "time":["%s"],
                  "wind_speed_10m":[1.0],
                  "wind_direction_10m":[180],
                  "wind_gusts_10m":[3.0],
                  "precipitation":[0.0],
                  "weather_code":[1]}}
                """.formatted(time);
    }

    private static List<WeatherSeries.Hour> fetchedHours(FetchResult<WeatherSeries> result) {
        assertThat(result).isInstanceOf(FetchResult.Fetched.class);
        return ((FetchResult.Fetched<WeatherSeries>) result).value().hours();
    }

    private static void assertFailed(FetchResult<WeatherSeries> result, SourceProblem reason, Duration retryAfter) {
        assertThat(result).isEqualTo(new FetchResult.Failed<WeatherSeries>(reason, retryAfter));
    }

    private static String fixture() {
        try (InputStream in = OpenMeteoWeatherClientTest.class
                .getClassLoader()
                .getResourceAsStream("conditions/open-meteo-forecast.json")) {
            assertThat(in).isNotNull();
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
