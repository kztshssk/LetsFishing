package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.LetsFishingApplication;
import com.letsfishing.conditions.application.CachedForecast;
import com.letsfishing.conditions.application.ForecastCache;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.core.AppTime;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.ZonedDateTime;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * アプリを止めて起動し直しても、保存した予報と失敗の記録を読めることを確かめる（要件 7.7）。
 *
 * <p>同じ PostgreSQL のコンテナに対してアプリのコンテキストを 2 回起動する。
 */
class ForecastCacheRestartTest {

    /** compose.yaml の services.postgres.image と揃える。 */
    private static final PostgreSQLContainer POSTGRES =
            new PostgreSQLContainer(DockerImageName.parse("postgres:17.12"));

    private static final ForecastKey KEY = new ForecastKey(new BigDecimal("35.13"), new BigDecimal("139.61"));
    private static final LocalDate WINDOW_START = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 9, 30, 0, 0, AppTime.ZONE);

    @BeforeAll
    static void startDatabase() {
        POSTGRES.start();
    }

    @AfterAll
    static void stopDatabase() {
        POSTGRES.stop();
    }

    @Test
    void アプリを起動し直しても保存した予報と失敗の記録を読める() {
        ZonedDateTime failedAt = FETCHED_AT.plusHours(3);
        ZonedDateTime retryNotBefore = failedAt.plusMinutes(5);

        try (ConfigurableApplicationContext first = startApplication()) {
            ForecastCache cache = first.getBean(ForecastCache.class);
            cache.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);
            cache.saveMarine(KEY, SeriesJsonTest.marineSeries(), WINDOW_START, FETCHED_AT);
            cache.recordFailure(ForecastKind.MARINE, KEY, failedAt, retryNotBefore);
        }

        try (ConfigurableApplicationContext second = startApplication()) {
            ForecastCache cache = second.getBean(ForecastCache.class);
            assertThat(cache.findWeather(KEY))
                    .contains(new CachedForecast<>(
                            new CachedForecast.Saved<>(SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT),
                            null,
                            null));
            assertThat(cache.findMarine(KEY))
                    .contains(new CachedForecast<>(
                            new CachedForecast.Saved<>(SeriesJsonTest.marineSeries(), WINDOW_START, FETCHED_AT),
                            failedAt,
                            retryNotBefore));
        }
    }

    private static ConfigurableApplicationContext startApplication() {
        return new SpringApplicationBuilder(LetsFishingApplication.class)
                .web(WebApplicationType.NONE)
                .properties(
                        "spring.datasource.url=" + POSTGRES.getJdbcUrl(),
                        "spring.datasource.username=" + POSTGRES.getUsername(),
                        "spring.datasource.password=" + POSTGRES.getPassword(),
                        "spring.docker.compose.enabled=false")
                .run();
    }
}
