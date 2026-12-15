package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.CannotCreateTransactionException;

/**
 * 観測地点マスタのアダプタが、DB の失敗を例外にせず、WARN を 1 回出して出力 port の約束に変えることを確かめる（要件 5.2、8.2、error-handling.md）。
 *
 * <p>{@code findAll} は DB の失敗を {@link java.util.Optional#empty()}、空のマスタを空の一覧として区別する。{@code findByCode} は区別しない。
 */
class TideStationAdapterFailureTest {

    private final TideStationJpaRepository jpaRepository = mock(TideStationJpaRepository.class);
    private final TideStationAdapter adapter = new TideStationAdapter(jpaRepository);

    private ListAppender<ILoggingEvent> logs;
    private Logger logger;

    @BeforeEach
    void setUp() {
        logger = (Logger) LoggerFactory.getLogger(TideStationAdapter.class);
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
    void 全件の読み出しの失敗はOptionalの空にしてWARNを1回出す() {
        when(jpaRepository.findAll()).thenThrow(new DataAccessResourceFailureException("connection refused"));

        assertThat(adapter.findAll()).isEmpty();

        assertSingleWarn("DataAccessResourceFailureException");
    }

    @Test
    void マスタが空なら空の一覧を返しDBの失敗と区別する() {
        when(jpaRepository.findAll()).thenReturn(List.of());

        assertThat(adapter.findAll()).contains(List.of());

        assertThat(logs.list).isEmpty();
    }

    @Test
    void 地点記号での読み出しの失敗は空にしてWARNを1回出す() {
        when(jpaRepository.findById(any())).thenThrow(new QueryTimeoutException("timeout"));

        assertThat(adapter.findByCode("WN")).isEmpty();

        assertSingleWarn("QueryTimeoutException");
        assertThat(logs.list.getFirst().getFormattedMessage()).contains("WN");
    }

    @Test
    void DBにつながらずトランザクションを始められない読み出しもWARNを1回ずつ出す() {
        when(jpaRepository.findAll())
                .thenThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"));
        when(jpaRepository.findById(any()))
                .thenThrow(new CannotCreateTransactionException("Could not open JPA EntityManager"));

        assertThat(adapter.findAll()).isEmpty();
        assertThat(adapter.findByCode("WN")).isEmpty();

        assertThat(logs.list)
                .hasSize(2)
                .allSatisfy(
                        event -> assertThat(event.getFormattedMessage()).contains("CannotCreateTransactionException"));
    }

    private void assertSingleWarn(String exceptionName) {
        assertThat(logs.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.WARN);
            assertThat(event.getFormattedMessage()).contains(exceptionName);
            assertThat(event.getThrowableProxy()).isNull();
        });
    }
}
