package com.letsfishing.conditions.adapter.out.persistence;

import com.letsfishing.conditions.application.CachedTideTable;
import com.letsfishing.conditions.application.TideTableCache;
import com.letsfishing.core.AppTime;
import java.time.ZonedDateTime;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Component;
import org.springframework.transaction.TransactionException;

/**
 * 出力 port {@link TideTableCache} の JPA による実装。{@code tide_table_cache} テーブルだけを読み書きする（要件 7.4、7.5、7.7）。
 *
 * <ul>
 *   <li>地点・年ごとに 1 行を持ち、本文（{@code FOUND}）・掲載なし（{@code NOT_PUBLISHED}）・失敗（{@code FAILED}）のどれかを時刻とともに上書きする
 *   <li>時刻は瞬間として保存し、{@link AppTime#ZONE} の時刻で返す
 *   <li>本文のない {@code FOUND} の行（手作業の変更などで壊れた行）は「記録なし」として扱い、取り直させる
 *   <li><b>DB の失敗は例外にしない</b>: キャッシュは作り直せるデータなので、{@link DataAccessException}（と、接続できずにトランザクションを始められないときの {@link TransactionException}）を捕まえて WARN を 1
 *       回出し、読み出しは「なし」、書き込みは何もしない（要件 8.2、error-handling.md）
 * </ul>
 *
 * <p>ログには潮位表の本文を出さない（例外の型の名前だけを出す）。
 */
@Component
public class TideTableCacheAdapter implements TideTableCache {

    private static final Logger log = LoggerFactory.getLogger(TideTableCacheAdapter.class);

    private static final String FOUND = "FOUND";
    private static final String NOT_PUBLISHED = "NOT_PUBLISHED";
    private static final String FAILED = "FAILED";

    private final TideTableCacheJpaRepository jpaRepository;

    TideTableCacheAdapter(TideTableCacheJpaRepository jpaRepository) {
        this.jpaRepository = jpaRepository;
    }

    @Override
    public Optional<CachedTideTable> find(String stationCode, int year) {
        Optional<TideTableCacheJpaEntity> row;
        try {
            row = jpaRepository.findById(new TideTableCacheJpaEntity.Key(stationCode, toYear(year)));
        } catch (DataAccessException | TransactionException e) {
            warnDatabaseFailure("read", stationCode, year, e);
            return Optional.empty();
        }
        return row.flatMap(TideTableCacheAdapter::toCached);
    }

    @Override
    public void saveFound(String stationCode, int year, String text, ZonedDateTime fetchedAt) {
        upsert("save", stationCode, year, FOUND, fetchedAt, text);
    }

    @Override
    public void saveNotPublished(String stationCode, int year, ZonedDateTime checkedAt) {
        upsert("save not published", stationCode, year, NOT_PUBLISHED, checkedAt, null);
    }

    @Override
    public void recordFailure(String stationCode, int year, ZonedDateTime failedAt) {
        upsert("record failure", stationCode, year, FAILED, failedAt, null);
    }

    private void upsert(
            String operation, String stationCode, int year, String status, ZonedDateTime at, @Nullable String content) {
        try {
            jpaRepository.upsert(stationCode, toYear(year), status, at.toInstant(), content);
        } catch (DataAccessException | TransactionException e) {
            warnDatabaseFailure(operation, stationCode, year, e);
        }
    }

    private static Optional<CachedTideTable> toCached(TideTableCacheJpaEntity entity) {
        ZonedDateTime at = entity.getCheckedAt().atZone(AppTime.ZONE);
        String content = entity.getContent();
        return switch (entity.getStatus()) {
            case FOUND -> {
                if (content == null) {
                    log.warn(
                            "Tide table cache has FOUND row without content, treated as not recorded: station={} year={}",
                            entity.getKey().stationCode(),
                            entity.getKey().year());
                    yield Optional.empty();
                }
                yield Optional.of(new CachedTideTable.Found(content, at));
            }
            case NOT_PUBLISHED -> Optional.of(new CachedTideTable.NotPublished(at));
            case FAILED -> Optional.of(new CachedTideTable.Failed(at));
            default -> {
                // 表の CHECK 制約で起きないが、起きても取り直せるよう記録なしにする
                log.warn(
                        "Tide table cache has unknown status, treated as not recorded: station={} year={} status={}",
                        entity.getKey().stationCode(),
                        entity.getKey().year(),
                        entity.getStatus());
                yield Optional.empty();
            }
        };
    }

    /** 列が smallint なので short にする。年は 4 桁なので収まる。 */
    private static short toYear(int year) {
        if (year < Short.MIN_VALUE || year > Short.MAX_VALUE) {
            throw new IllegalArgumentException("year out of range: " + year);
        }
        return (short) year;
    }

    private static void warnDatabaseFailure(String operation, String stationCode, int year, RuntimeException e) {
        log.warn(
                "Tide table cache {} failed, continuing without cache: station={} year={} detail={}",
                operation,
                stationCode,
                year,
                PersistenceFailures.detail(e));
    }
}
