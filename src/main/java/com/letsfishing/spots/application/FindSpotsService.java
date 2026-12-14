package com.letsfishing.spots.application;

import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotView;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotOrder;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.function.Predicate;

/**
 * {@link FindSpotsUseCase} の実装。呼ばれるたびに保存先から読み、名前順（{@link SpotOrder#BY_NAME}）に並べて返す。
 *
 * <p>アプリのメモリにはキャッシュしない。返すリストは変更できない。Bean は {@code config} で生成する。
 */
public class FindSpotsService implements FindSpotsUseCase {

    private final SpotRepository repository;

    public FindSpotsService(SpotRepository repository) {
        this.repository = Objects.requireNonNull(repository, "repository must not be null");
    }

    @Override
    public List<SpotView> findAll() {
        return findSorted(spot -> true);
    }

    @Override
    public List<SpotView> findComparisonTargets() {
        return findSorted(Spot::comparisonTarget);
    }

    @Override
    public Optional<SpotView> findById(SpotId id) {
        return repository.findById(id).map(Spot::toView);
    }

    private List<SpotView> findSorted(Predicate<Spot> condition) {
        return List.copyOf(repository.findAll().stream()
                .filter(condition)
                .sorted(SpotOrder.BY_NAME)
                .map(Spot::toView)
                .toList());
    }
}
