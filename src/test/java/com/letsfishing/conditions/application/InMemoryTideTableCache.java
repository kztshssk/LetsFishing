package com.letsfishing.conditions.application;

import java.time.ZonedDateTime;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;

/**
 * テスト用の、メモリ上の {@link TideTableCache}。
 *
 * <ul>
 *   <li>地点・年ごとに 1 件を持ち、書き込みは上書きする（{@code tide_table_cache} の主キーと同じ）
 *   <li>{@link #failing()} で DB の失敗を真似る。port の約束どおり、読み出しは なし、書き込みは何もしない
 *   <li>書き込みの回数を {@link #writes()} で数える
 * </ul>
 */
final class InMemoryTideTableCache implements TideTableCache {

    private record RowKey(String stationCode, int year) {}

    private final Map<RowKey, CachedTideTable> rows = new HashMap<>();
    private boolean failing;
    private int writes;

    /** 以降の読み書きを DB の失敗として扱う。 */
    InMemoryTideTableCache failing() {
        this.failing = true;
        return this;
    }

    /** 失敗した書き込みを除く、書き込みの回数。 */
    int writes() {
        return writes;
    }

    @Override
    public Optional<CachedTideTable> find(String stationCode, int year) {
        if (failing) {
            return Optional.empty();
        }
        return Optional.ofNullable(rows.get(new RowKey(stationCode, year)));
    }

    @Override
    public void saveFound(String stationCode, int year, String text, ZonedDateTime fetchedAt) {
        put(stationCode, year, new CachedTideTable.Found(text, fetchedAt));
    }

    @Override
    public void saveNotPublished(String stationCode, int year, ZonedDateTime checkedAt) {
        put(stationCode, year, new CachedTideTable.NotPublished(checkedAt));
    }

    @Override
    public void recordFailure(String stationCode, int year, ZonedDateTime failedAt) {
        put(stationCode, year, new CachedTideTable.Failed(failedAt));
    }

    private void put(String stationCode, int year, CachedTideTable row) {
        if (failing) {
            return;
        }
        rows.put(new RowKey(stationCode, year), row);
        writes++;
    }
}
