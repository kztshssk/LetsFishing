package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyShort;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.core.AppTime;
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
 * 潮位表のキャッシュのアダプタが、DB の失敗を例外にせず、WARN を 1 回出して出力 port の約束（読み出しは なし、書き込みは何もしない）に変えることを確かめる（要件 8.2、error-handling.md）。
 */
class TideTableCacheAdapterFailureTest {

    private static final String SECRET_TEXT = "secret-tide-table-body";
    private static final ZonedDateTime AT = ZonedDateTime.of(2026, 12, 15, 9, 30, 0, 0, AppTime.ZONE);

    private final TideTableCacheJpaRepository jpaRepository = mock(TideTableCacheJpaRepository.class);
    private final TideTableCacheAdapter adapter = new TideTableCacheAdapter(jpaRepository);

    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        logger = (Logger) LoggerFactory.getLogger(TideTableCacheAdapter.class);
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
    void 読み出しの失敗はなしにしてWARNを1回出す() {
        when(jpaRepository.findById(any())).thenThrow(new DataAccessResourceFailureException("connection refused"));

        assertThat(adapter.find("QS", 2026)).isEmpty();

        assertSingleWarn("DataAccessResourceFailureException");
    }

    @Test
    void 本文の書き込みの失敗は何もせずWARNを1回出し本文を出さない() {
        doThrow(new QueryTimeoutException("timeout " + SECRET_TEXT))
                .when(jpaRepository)
                .upsert(anyString(), anyShort(), anyString(), any(), any());

        adapter.saveFound("QS", 2026, SECRET_TEXT, AT);

        assertSingleWarn("QueryTimeoutException");
        assertThat(logs.list.getFirst().getFormattedMessage()).doesNotContain(SECRET_TEXT);
        assertThat(logs.list.getFirst().getThrowableProxy()).isNull();
    }

    @Test
    void 掲載なしと失敗の記録の書き込みの失敗も何もせずWARNを1回ずつ出す() {
        doThrow(new DataAccessResourceFailureException("connection refused"))
                .when(jpaRepository)
                .upsert(anyString(), anyShort(), anyString(), any(), any());

        adapter.saveNotPublished("QS", 2026, AT);
        adapter.recordFailure("QS", 2026, AT);

        assertThat(logs.list).hasSize(2).allSatisfy(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains("QS").contains("2026");
        });
    }

    @Test
    void DBにつながらずトランザクションを始められない読み書きもWARNを1回ずつ出す() {
        when(jpaRepository.findById(any()))
                .thenThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"));
        doThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"))
                .when(jpaRepository)
                .upsert(anyString(), anyShort(), anyString(), any(), any());

        assertThat(adapter.find("QS", 2026)).isEmpty();
        adapter.saveFound("QS", 2026, SECRET_TEXT, AT);

        assertThat(logs.list)
                .hasSize(2)
                .allSatisfy(
                        event -> assertThat(event.getFormattedMessage()).contains("CannotCreateTransactionException"));
    }

    @Test
    void 本文のない状態FOUNDの行は記録なしにしてWARNを1回出す() {
        TideTableCacheJpaEntity row = new TideTableCacheJpaEntity(
                new TideTableCacheJpaEntity.Key("QS", (short) 2026), "FOUND", AT.toInstant(), null);
        when(jpaRepository.findById(any())).thenReturn(Optional.of(row));

        assertThat(adapter.find("QS", 2026)).isEmpty();

        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains("QS").contains("2026");
        });
    }

    @Test
    void 読み出しに成功すればログを出さない() {
        when(jpaRepository.findById(any())).thenReturn(Optional.empty());

        assertThat(adapter.find("QS", 2026)).isEmpty();

        assertThat(logs.list).isEmpty();
    }

    private void assertSingleWarn(String exceptionName) {
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage())
                    .contains("QS")
                    .contains("2026")
                    .contains(exceptionName);
        });
    }
}
