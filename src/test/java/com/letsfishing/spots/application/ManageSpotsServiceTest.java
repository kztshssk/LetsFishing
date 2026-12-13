package com.letsfishing.spots.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotName;
import jakarta.transaction.Transactional;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.List;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;

class ManageSpotsServiceTest {

    private final InMemorySpotRepository repository = new InMemorySpotRepository();
    private final ManageSpotsService service = new ManageSpotsService(repository);

    private static SpotDraft draft(String name) {
        return draft(name, null, false, null);
    }

    private static SpotDraft draft(
            String name, @Nullable String memo, boolean comparisonTarget, @Nullable String tideStationCode) {
        return new SpotDraft(
                name, new Coordinates(35, 139), SpotType.BREAKWATER, 90, memo, comparisonTarget, tideStationCode);
    }

    private static Spot spot(String name) {
        return Spot.register(SpotId.generate(), draft(name));
    }

    private Spot stored(SpotId id) {
        return repository.findById(id).orElseThrow();
    }

    // ---- register ----

    @Test
    void 登録すると新しい識別子を返して保存する() {
        SpotId id = service.register(draft("あじ浜", "朝まずめが良い", true, "tk"));

        Spot saved = stored(id);
        assertThat(saved.name().value()).isEqualTo("あじ浜");
        assertThat(saved.memo()).isEqualTo("朝まずめが良い"); // 1.6
        assertThat(saved.comparisonTarget()).isTrue();
        assertThat(saved.tideStationCode()).isNotNull();
        assertThat(saved.tideStationCode().value()).isEqualTo("TK"); // 1.7 小文字は大文字にそろえる
    }

    @Test
    void 登録で空白だけのメモと観測地点コードはなしにする() {
        SpotId id = service.register(draft("あじ浜", " 　 ", false, "  "));

        assertThat(stored(id).memo()).isNull();
        assertThat(stored(id).tideStationCode()).isNull();
    }

    @Test
    void 登録で名前が重複していれば例外にして保存しない() {
        repository.with(spot("あじ浜"));

        assertThatThrownBy(() -> service.register(draft("あじ浜")))
                .isInstanceOf(DuplicateSpotNameException.class)
                .hasMessageContaining("あじ浜");
        assertThat(repository.findAll()).hasSize(1);
    }

    @Test
    void 前後の全角スペースを除いた名前が一致すれば重複にする() {
        repository.with(spot("あじ浜"));

        assertThatThrownBy(() -> service.register(draft("　あじ浜 "))).isInstanceOf(DuplicateSpotNameException.class);
    }

    @Test
    void 保存先が一意制約の違反で投げた重複の例外はそのまま上げる() {
        // 判定と保存の間に別の利用者が同じ名前を保存した場合（existsByName は false でも save が失敗する）
        repository.with(spot("あじ浜"));
        SpotRepository racing = new DelegatingRepository(repository) {
            @Override
            public boolean existsByName(SpotName name, @Nullable SpotId excluding) {
                return false;
            }
        };
        ManageSpotsService racingService = new ManageSpotsService(racing);

        assertThatThrownBy(() -> racingService.register(draft("あじ浜"))).isInstanceOf(DuplicateSpotNameException.class);
        assertThat(repository.findAll()).hasSize(1);
    }

    // ---- update ----

    @Test
    void 編集すると識別子を変えずに内容を置き換える() {
        Spot original = spot("あじ浜");
        repository.with(original);

        service.update(original.id(), draft("さば港", "テトラ帯", true, "tk"));

        Spot saved = stored(original.id());
        assertThat(saved.name().value()).isEqualTo("さば港");
        assertThat(saved.memo()).isEqualTo("テトラ帯");
        assertThat(saved.comparisonTarget()).isTrue();
        assertThat(saved.tideStationCode().value()).isEqualTo("TK");
        assertThat(repository.findAll()).hasSize(1);
    }

    @Test
    void 編集で自分自身の名前は重複にしない() {
        Spot original = spot("あじ浜");
        repository.with(original);

        service.update(original.id(), draft(" あじ浜", "メモ", false, null));

        assertThat(stored(original.id()).memo()).isEqualTo("メモ");
    }

    @Test
    void 編集で別の釣り場の名前は重複にする() {
        Spot target = spot("あじ浜");
        repository.with(target, spot("さば港"));

        assertThatThrownBy(() -> service.update(target.id(), draft("さば港")))
                .isInstanceOf(DuplicateSpotNameException.class);
        assertThat(stored(target.id()).name().value()).isEqualTo("あじ浜");
    }

    @Test
    void 編集対象がなければ見つからない例外にする() {
        SpotId missing = SpotId.generate();

        assertThatThrownBy(() -> service.update(missing, draft("あじ浜"))).isInstanceOf(SpotNotFoundException.class);
        assertThat(repository.findAll()).isEmpty();
    }

    @Test
    void 編集で観測地点コードを空にすると上書きを解除する() {
        Spot original = Spot.register(SpotId.generate(), draft("あじ浜", "メモ", false, "TK"));
        repository.with(original);

        service.update(original.id(), draft("あじ浜", "", false, ""));

        assertThat(stored(original.id()).tideStationCode()).isNull();
        assertThat(stored(original.id()).memo()).isNull();
    }

    // ---- changeComparisonTarget ----

    @Test
    void 比較対象フラグを切り替えて保存し結果を返す() {
        Spot original = Spot.register(SpotId.generate(), draft("あじ浜", "メモ", false, "TK"));
        repository.with(original);

        SpotView view = service.changeComparisonTarget(original.id(), true);

        assertThat(view.comparisonTarget()).isTrue();
        assertThat(view.id()).isEqualTo(original.id());
        assertThat(view.memo()).isEqualTo("メモ");
        assertThat(stored(original.id()).comparisonTarget()).isTrue();

        assertThat(service.changeComparisonTarget(original.id(), false).comparisonTarget())
                .isFalse();
        assertThat(stored(original.id()).comparisonTarget()).isFalse();
    }

    @Test
    void 切り替える対象がなければ見つからない例外にする() {
        assertThatThrownBy(() -> service.changeComparisonTarget(SpotId.generate(), true))
                .isInstanceOf(SpotNotFoundException.class);
    }

    // ---- delete ----

    @Test
    void 削除すると保存先から消える() {
        Spot target = spot("あじ浜");
        Spot other = spot("さば港");
        repository.with(target, other);

        service.delete(target.id());

        assertThat(repository.findById(target.id())).isEqualTo(Optional.empty());
        assertThat(repository.findAll()).extracting(Spot::id).containsExactly(other.id());
    }

    @Test
    void 削除する対象がなければ見つからない例外にする() {
        assertThatThrownBy(() -> service.delete(SpotId.generate())).isInstanceOf(SpotNotFoundException.class);
    }

    // ---- isNameAvailable ----

    @Test
    void 使われていない名前は使える() {
        repository.with(spot("あじ浜"));

        assertThat(service.isNameAvailable("さば港", null)).isTrue();
    }

    @Test
    void 使われている名前は前後の空白を除いて判定し使えない() {
        repository.with(spot("あじ浜"));

        assertThat(service.isNameAvailable("あじ浜", null)).isFalse();
        assertThat(service.isNameAvailable("　あじ浜 ", null)).isFalse();
    }

    @Test
    void 除く釣り場の名前は使える() {
        Spot self = spot("あじ浜");
        repository.with(self, spot("さば港"));

        assertThat(service.isNameAvailable("あじ浜", self.id())).isTrue();
        assertThat(service.isNameAvailable("さば港", self.id())).isFalse();
    }

    @Test
    void 空の名前は判定の対象にせず使えるとする() {
        // 空は入力の検証が別に指摘するので、重複の指摘を重ねない
        repository.with(spot("あじ浜"));

        assertThat(service.isNameAvailable("", null)).isTrue();
        assertThat(service.isNameAvailable(" 　 ", null)).isTrue();
    }

    @Test
    void 長すぎる名前でも例外にせず使われているかだけを判定する() {
        String tooLong = "あ".repeat(51);
        repository.with(Spot.restore(
                SpotId.generate().value(), tooLong, 35, 139, SpotType.BREAKWATER.name(), 90, null, false, null));

        assertThat(service.isNameAvailable(tooLong, null)).isFalse();
        assertThat(service.isNameAvailable("い".repeat(51), null)).isTrue();
    }

    // ---- トランザクションの代理 ----

    @Test
    void クラスと公開メソッドは代理を作れるよう_finalにせずトランザクションにする() {
        assertThat(Modifier.isFinal(ManageSpotsService.class.getModifiers())).isFalse();
        assertThat(ManageSpotsService.class.isAnnotationPresent(Transactional.class))
                .isTrue();
        List<Method> publicMethods = List.of(ManageSpotsService.class.getDeclaredMethods()).stream()
                .filter(method -> Modifier.isPublic(method.getModifiers()))
                .toList();
        assertThat(publicMethods).isNotEmpty().noneMatch(method -> Modifier.isFinal(method.getModifiers()));
    }

    /** 一部のメソッドだけを差し替えるための、委譲するだけの {@link SpotRepository}。 */
    private static class DelegatingRepository implements SpotRepository {

        private final SpotRepository delegate;

        DelegatingRepository(SpotRepository delegate) {
            this.delegate = delegate;
        }

        @Override
        public List<Spot> findAll() {
            return delegate.findAll();
        }

        @Override
        public Optional<Spot> findById(SpotId id) {
            return delegate.findById(id);
        }

        @Override
        public boolean existsByName(SpotName name, @Nullable SpotId excluding) {
            return delegate.existsByName(name, excluding);
        }

        @Override
        public void save(Spot spot) {
            delegate.save(spot);
        }

        @Override
        public boolean deleteById(SpotId id) {
            return delegate.deleteById(id);
        }
    }
}
