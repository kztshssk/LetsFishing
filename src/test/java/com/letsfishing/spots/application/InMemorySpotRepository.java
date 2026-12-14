package com.letsfishing.spots.application;

import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotName;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * テスト用の、メモリ上の {@link SpotRepository}。
 *
 * <ul>
 *   <li>{@link #findAll()} は追加した順で返す（並び順を約束しない port の性質を、呼ぶ側が名前順に並べ直すことで確かめられるようにする）
 *   <li>{@link #existsByName} は名前の値（前後の空白を除いたもの）の完全一致で判定する
 *   <li>{@link #save} は DB の一意制約を真似て、別の識別子の釣り場に同じ名前があれば {@link DuplicateSpotNameException} にする
 * </ul>
 */
final class InMemorySpotRepository implements SpotRepository {

    private final Map<SpotId, Spot> spots = new LinkedHashMap<>();

    /** 検査を通さずに釣り場を入れる（テストの前提を作るため）。 */
    InMemorySpotRepository with(Spot... initial) {
        for (Spot spot : initial) {
            spots.put(spot.id(), spot);
        }
        return this;
    }

    @Override
    public List<Spot> findAll() {
        return new ArrayList<>(spots.values());
    }

    @Override
    public Optional<Spot> findById(SpotId id) {
        return Optional.ofNullable(spots.get(id));
    }

    @Override
    public boolean existsByName(SpotName name, @Nullable SpotId excluding) {
        return spots.values().stream()
                .filter(spot -> !spot.id().equals(excluding))
                .anyMatch(spot -> spot.name().value().equals(name.value()));
    }

    @Override
    public void save(Spot spot) {
        if (existsByName(spot.name(), spot.id())) {
            throw new DuplicateSpotNameException(spot.name().value());
        }
        spots.put(spot.id(), spot);
    }

    @Override
    public boolean deleteById(SpotId id) {
        return spots.remove(id) != null;
    }
}
