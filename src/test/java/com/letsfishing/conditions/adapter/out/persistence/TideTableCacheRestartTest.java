package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.LetsFishingApplication;
import com.letsfishing.conditions.application.CachedTideTable;
import com.letsfishing.conditions.application.TideTableCache;
import com.letsfishing.core.AppTime;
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
 * アプリを止めて起動し直しても、保存した潮位表・掲載なし・失敗の記録を読めることを確かめる（要件 7.4、7.5、7.7）。
 *
 * <p>同じ PostgreSQL のコンテナに対してアプリのコンテキストを 2 回起動する。
 */
class TideTableCacheRestartTest {

    /** compose.yaml の services.postgres.image と揃える。 */
    private static final PostgreSQLContainer POSTGRES =
            new PostgreSQLContainer(DockerImageName.parse("postgres:17.12"));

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
    void アプリを起動し直しても保存した潮位表と掲載なしと失敗の記録を読める() {
        try (ConfigurableApplicationContext first = startApplication()) {
            TideTableCache cache = first.getBean(TideTableCache.class);
            cache.saveFound("QS", 2026, "潮位表の本文\n", FETCHED_AT);
            cache.saveNotPublished("QS", 2027, FETCHED_AT.plusMinutes(1));
            cache.recordFailure("TK", 2026, FETCHED_AT.plusMinutes(2));
        }

        try (ConfigurableApplicationContext second = startApplication()) {
            TideTableCache cache = second.getBean(TideTableCache.class);
            assertThat(cache.find("QS", 2026)).contains(new CachedTideTable.Found("潮位表の本文\n", FETCHED_AT));
            assertThat(cache.find("QS", 2027)).contains(new CachedTideTable.NotPublished(FETCHED_AT.plusMinutes(1)));
            assertThat(cache.find("TK", 2026)).contains(new CachedTideTable.Failed(FETCHED_AT.plusMinutes(2)));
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
