package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.letsfishing.TestcontainersConfiguration;
import com.letsfishing.conditions.application.CachedTideTable;
import com.letsfishing.core.AppTime;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * 潮位表のキャッシュのアダプタを、Flyway で作った PostgreSQL 17 に対して確かめる（要件 7.4、7.5、7.7）。
 *
 * <p>本番と同じく、アダプタの呼び出しごとに別のトランザクションで動かすため、テストのトランザクションは使わない。
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfiguration.class, TideTableCacheAdapter.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class TideTableCacheAdapterTest {

    private static final String TEXT = "潮位表の本文 1\n潮位表の本文 2\n";
    private static final ZonedDateTime FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 9, 30, 15, 0, AppTime.ZONE);

    @Autowired
    TideTableCacheAdapter adapter;

    @Autowired
    JdbcTemplate jdbcTemplate;

    @BeforeEach
    void clean() {
        jdbcTemplate.update("DELETE FROM tide_table_cache");
    }

    @Test
    void 記録がなければ空() {
        assertThat(adapter.find("QS", 2026)).isEmpty();
    }

    @Test
    void 本文を保存すると同じ本文と取得時刻で読み出せる() {
        adapter.saveFound("QS", 2026, TEXT, FETCHED_AT);

        assertThat(adapter.find("QS", 2026)).contains(new CachedTideTable.Found(TEXT, FETCHED_AT));
    }

    @Test
    void 本文は状態FOUNDとして地点と年の行に保存される() {
        adapter.saveFound("QS", 2026, TEXT, FETCHED_AT);

        assertThat(jdbcTemplate.queryForMap(
                        "SELECT status, content FROM tide_table_cache WHERE station_code = 'QS' AND year = 2026"))
                .containsEntry("status", "FOUND")
                .containsEntry("content", TEXT);
    }

    @Test
    void 掲載なしを記録すると確かめた時刻とともに読み出せる() {
        adapter.saveNotPublished("ZZ", 2027, FETCHED_AT);

        assertThat(adapter.find("ZZ", 2027)).contains(new CachedTideTable.NotPublished(FETCHED_AT));
        assertThat(jdbcTemplate.queryForMap(
                        "SELECT status, content FROM tide_table_cache WHERE station_code = 'ZZ' AND year = 2027"))
                .containsEntry("status", "NOT_PUBLISHED")
                .containsEntry("content", null);
    }

    @Test
    void 失敗を記録すると失敗の時刻とともに読み出せる() {
        adapter.recordFailure("QS", 2026, FETCHED_AT);

        assertThat(adapter.find("QS", 2026)).contains(new CachedTideTable.Failed(FETCHED_AT));
        assertThat(jdbcTemplate.queryForObject(
                        "SELECT status FROM tide_table_cache WHERE station_code = 'QS' AND year = 2026", String.class))
                .isEqualTo("FAILED");
    }

    @Test
    void 地点や年が違えば別に保存される() {
        adapter.saveFound("QS", 2026, TEXT, FETCHED_AT);

        assertThat(adapter.find("QS", 2027)).isEmpty();
        assertThat(adapter.find("TK", 2026)).isEmpty();
    }

    @Test
    void 同じ地点と年に書き込み直すと上書きされ行は1つのまま() {
        adapter.recordFailure("QS", 2026, FETCHED_AT);
        adapter.saveFound("QS", 2026, TEXT, FETCHED_AT.plusHours(1));

        assertThat(adapter.find("QS", 2026)).contains(new CachedTideTable.Found(TEXT, FETCHED_AT.plusHours(1)));

        adapter.saveNotPublished("QS", 2026, FETCHED_AT.plusHours(2));

        assertThat(adapter.find("QS", 2026)).contains(new CachedTideTable.NotPublished(FETCHED_AT.plusHours(2)));
        assertThat(jdbcTemplate.queryForList("SELECT content FROM tide_table_cache", String.class))
                .containsExactly((String) null);
    }

    @Test
    void 時刻はAsia_Tokyoで同じ瞬間として返す() {
        adapter.saveFound("QS", 2026, TEXT, FETCHED_AT.withZoneSameInstant(ZoneOffset.UTC));

        assertThat(adapter.find("QS", 2026)).hasValueSatisfying(cached -> {
            assertThat(cached).isInstanceOf(CachedTideTable.Found.class);
            ZonedDateTime fetchedAt = ((CachedTideTable.Found) cached).fetchedAt();
            assertThat(fetchedAt).isEqualTo(FETCHED_AT);
            assertThat(fetchedAt.getZone()).isEqualTo(AppTime.ZONE);
        });
    }

    @Test
    void 本文のない状態FOUNDの行は記録なしとして扱う() {
        jdbcTemplate.update("INSERT INTO tide_table_cache (station_code, year, status, checked_at, content)"
                + " VALUES ('QS', 2026, 'FOUND', now(), NULL)");

        assertThat(adapter.find("QS", 2026)).isEmpty();
    }

    @Test
    void 同じ地点と年に同時に書き込んでも主キーの違反にならない() throws Exception {
        Logger logger = (Logger) LoggerFactory.getLogger(TideTableCacheAdapter.class);
        ListAppender<ILoggingEvent> logs = new ListAppender<>();
        logs.start();
        logger.addAppender(logs);
        int writers = 8;
        List<Callable<Void>> tasks = new ArrayList<>();
        for (int i = 0; i < writers; i++) {
            ZonedDateTime at = FETCHED_AT.plusMinutes(i);
            tasks.add(() -> {
                adapter.saveFound("QS", 2026, TEXT, at);
                return null;
            });
        }
        try (ExecutorService executor = Executors.newFixedThreadPool(writers)) {
            for (Future<Void> future : executor.invokeAll(tasks)) {
                future.get();
            }
        } finally {
            logger.detachAppender(logs);
        }

        // アダプタは DB の失敗を WARN にして飲み込むので、主キーの違反が起きていないことはログで確かめる
        assertThat(logs.list).isEmpty();
        assertThat(adapter.find("QS", 2026))
                .hasValueSatisfying(cached -> assertThat(cached).isInstanceOf(CachedTideTable.Found.class));
        assertThat(jdbcTemplate.queryForObject("SELECT count(*) FROM tide_table_cache", Integer.class))
                .isEqualTo(1);
    }
}
