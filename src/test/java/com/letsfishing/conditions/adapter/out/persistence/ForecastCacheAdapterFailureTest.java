package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.conditions.application.CachedForecast;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.core.AppTime;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.Optional;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.CannotCreateTransactionException;

/**
 * DB の失敗を例外にせず、WARN を 1 回出して出力 port の約束（読み出しは なし、書き込みは何もしない）に変えることを確かめる（要件 8.2、error-handling.md）。
 */
class ForecastCacheAdapterFailureTest {

    private static final ForecastKey KEY = new ForecastKey(new BigDecimal("35.13"), new BigDecimal("139.61"));
    private static final LocalDate WINDOW_START = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 9, 30, 0, 0, AppTime.ZONE);

    private final ForecastCacheJpaRepository jpaRepository = mock(ForecastCacheJpaRepository.class);
    private final ForecastCacheAdapter adapter = new ForecastCacheAdapter(jpaRepository);

    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        logger = (Logger) LoggerFactory.getLogger(ForecastCacheAdapter.class);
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
    void 気象予報の読み出しの失敗はなしにしてWARNを1回出す() {
        when(jpaRepository.findById(any())).thenThrow(new DataAccessResourceFailureException("connection refused"));

        assertThat(adapter.findWeather(KEY)).isEmpty();

        assertSingleWarn("WEATHER", "DataAccessResourceFailureException");
    }

    @Test
    void 海洋予報の読み出しの失敗はなしにしてWARNを1回出す() {
        when(jpaRepository.findById(any())).thenThrow(new QueryTimeoutException("timeout"));

        assertThat(adapter.findMarine(KEY)).isEmpty();

        assertSingleWarn("MARINE", "QueryTimeoutException");
    }

    @Test
    void 気象予報の書き込みの失敗は何もせずWARNを1回出し系列の本文を出さない() {
        doThrow(new DataAccessResourceFailureException("connection refused"))
                .when(jpaRepository)
                .upsertSaved(anyString(), any(), any(), any(), any(), anyString());

        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);

        assertSingleWarn("WEATHER", "DataAccessResourceFailureException");
        assertThat(logs.list.getFirst().getFormattedMessage()).doesNotContain("windSpeedMs");
        assertThat(logs.list.getFirst().getThrowableProxy()).isNull();
    }

    @Test
    void 海洋予報の書き込みの失敗は何もせずWARNを1回出し系列の本文を出さない() {
        doThrow(new QueryTimeoutException("timeout"))
                .when(jpaRepository)
                .upsertSaved(anyString(), any(), any(), any(), any(), anyString());

        adapter.saveMarine(KEY, SeriesJsonTest.marineSeries(), WINDOW_START, FETCHED_AT);

        assertSingleWarn("MARINE", "QueryTimeoutException");
        assertThat(logs.list.getFirst().getFormattedMessage()).doesNotContain("waveHeightM");
    }

    @Test
    void 失敗の記録の書き込みの失敗は何もせずWARNを1回出す() {
        doThrow(new DataAccessResourceFailureException("connection refused"))
                .when(jpaRepository)
                .upsertFailure(anyString(), any(), any(), any(), isNull());

        adapter.recordFailure(ForecastKind.WEATHER, KEY, FETCHED_AT, null);

        assertSingleWarn("WEATHER", "DataAccessResourceFailureException");
    }

    @Test
    void 読めないJSONは保存結果なしにしてWARNを1回出しJSONの本文を出さない() {
        ForecastCacheJpaEntity row = new ForecastCacheJpaEntity(
                new ForecastCacheJpaEntity.Key("WEATHER", KEY.latitudeKey(), KEY.longitudeKey()),
                WINDOW_START,
                FETCHED_AT.toInstant(),
                "{\"hours\":[{\"time\":\"secret-body\"}]}",
                FETCHED_AT.plusHours(1).toInstant(),
                null);
        when(jpaRepository.findById(any())).thenReturn(Optional.of(row));

        assertThat(adapter.findWeather(KEY)).contains(new CachedForecast<>(null, FETCHED_AT.plusHours(1), null));

        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains("WEATHER").doesNotContain("secret-body");
            assertThat(event.getThrowableProxy()).isNull();
        });
    }

    @Test
    void DBにつながらずトランザクションを始められない読み出しもなしにしてWARNを1回出す() {
        when(jpaRepository.findById(any()))
                .thenThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"));

        assertThat(adapter.findWeather(KEY)).isEmpty();

        assertSingleWarn("WEATHER", "CannotCreateTransactionException");
    }

    @Test
    void DBにつながらずトランザクションを始められない書き込みも何もせずWARNを1回出す() {
        doThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"))
                .when(jpaRepository)
                .upsertSaved(anyString(), any(), any(), any(), any(), anyString());
        doThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"))
                .when(jpaRepository)
                .upsertFailure(anyString(), any(), any(), any(), any());

        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);
        adapter.recordFailure(ForecastKind.MARINE, KEY, FETCHED_AT, FETCHED_AT.plusMinutes(5));

        assertThat(logs.list)
                .hasSize(2)
                .allSatisfy(
                        event -> assertThat(event.getFormattedMessage()).contains("CannotCreateTransactionException"));
    }

    @Test
    void 読み出しに成功すればログを出さない() {
        when(jpaRepository.findById(any())).thenReturn(Optional.empty());

        assertThat(adapter.findWeather(KEY)).isEmpty();

        assertThat(logs.list).isEmpty();
    }

    private void assertSingleWarn(String kind, String exceptionName) {
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains(kind)
                    .contains("35.13")
                    .contains("139.61")
                    .contains(exceptionName);
        });
    }
}
