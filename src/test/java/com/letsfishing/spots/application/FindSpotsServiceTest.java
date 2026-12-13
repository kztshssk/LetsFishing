package com.letsfishing.spots.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import com.letsfishing.spots.domain.Spot;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class FindSpotsServiceTest {

    private final InMemorySpotRepository repository = new InMemorySpotRepository();
    private final FindSpotsService service = new FindSpotsService(repository);

    private static Spot spot(String name, boolean comparisonTarget) {
        return Spot.register(
                SpotId.generate(),
                new SpotDraft(name, new Coordinates(35, 139), SpotType.BREAKWATER, 90, null, comparisonTarget, null));
    }

    private static List<String> namesOf(List<SpotView> views) {
        return views.stream().map(SpotView::name).toList();
    }

    @Test
    void 全件を日本語の名前順で返す() {
        // 保存先は並び順を約束しないので、名前順でない順に入れる
        repository.with(spot("さば港", false), spot("カサゴ磯", true), spot("あじ浜", true));

        assertThat(namesOf(service.findAll())).containsExactly("あじ浜", "カサゴ磯", "さば港");
    }

    @Test
    void 釣り場がなければ全件は空のリスト() {
        assertThat(service.findAll()).isEmpty();
    }

    @Test
    void 比較対象だけを全件と同じ順で返す() {
        repository.with(spot("さば港", true), spot("いわし堤防", false), spot("カサゴ磯", true), spot("あじ浜", true));

        assertThat(namesOf(service.findComparisonTargets())).containsExactly("あじ浜", "カサゴ磯", "さば港");
        assertThat(service.findComparisonTargets()).allMatch(SpotView::comparisonTarget);
    }

    @Test
    void 比較対象がなければ空のリスト() {
        repository.with(spot("あじ浜", false));

        assertThat(service.findComparisonTargets()).isEmpty();
    }

    @Test
    void 識別子で1件を返す() {
        Spot target = spot("あじ浜", true);
        repository.with(spot("さば港", false), target);

        assertThat(service.findById(target.id())).contains(target.toView());
    }

    @Test
    void 該当がなければ例外にせず空を返す() {
        repository.with(spot("あじ浜", true));

        assertThat(service.findById(SpotId.generate())).isEqualTo(Optional.empty());
    }

    @Test
    void 返した全件のリストは変更できない() {
        repository.with(spot("あじ浜", true));
        List<SpotView> views = service.findAll();
        SpotView extra = spot("さば港", true).toView();

        assertThatThrownBy(() -> views.add(extra)).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(views::clear).isInstanceOf(UnsupportedOperationException.class);
    }

    @Test
    void 返した比較対象のリストは変更できない() {
        repository.with(spot("あじ浜", true));
        List<SpotView> views = service.findComparisonTargets();
        SpotView extra = spot("さば港", true).toView();

        assertThatThrownBy(() -> views.add(extra)).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(views::clear).isInstanceOf(UnsupportedOperationException.class);
    }

    @Test
    void 返した結果はその後の保存先の変更で変わらない() {
        Spot original = spot("あじ浜", true);
        repository.with(original);
        List<SpotView> all = service.findAll();
        SpotView one = service.findById(original.id()).orElseThrow();

        repository.save(original.withComparisonTarget(false));
        repository.with(spot("さば港", true));

        assertThat(all).containsExactly(original.toView());
        assertThat(one.comparisonTarget()).isTrue();
    }
}
