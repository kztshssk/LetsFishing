package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.TideStation;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * テスト用の、メモリ上の {@link TideStationRepository}。
 *
 * <ul>
 *   <li>{@link #findAll()} は追加した順で返す（並び順は約束しない）
 *   <li>{@link #failing()} で DB の失敗を真似る。port の約束どおり、読み出しは なし（どちらも {@link Optional#empty()}）
 * </ul>
 */
final class InMemoryTideStationRepository implements TideStationRepository {

    private final Map<String, TideStation> stations = new LinkedHashMap<>();
    private boolean failing;

    /** 観測地点を入れる（テストの前提を作るため）。 */
    InMemoryTideStationRepository with(TideStation... initial) {
        for (TideStation station : initial) {
            stations.put(station.code(), station);
        }
        return this;
    }

    /** 以降の読み出しを DB の失敗として扱う。 */
    InMemoryTideStationRepository failing() {
        this.failing = true;
        return this;
    }

    @Override
    public Optional<List<TideStation>> findAll() {
        if (failing) {
            return Optional.empty();
        }
        return Optional.of(new ArrayList<>(stations.values()));
    }

    @Override
    public Optional<TideStation> findByCode(String code) {
        if (failing) {
            return Optional.empty();
        }
        return Optional.ofNullable(stations.get(code));
    }
}
