package com.letsfishing.spots.application;

import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotView;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotName;
import jakarta.transaction.Transactional;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * {@link ManageSpotsUseCase} の実装。1回の呼び出しを1つのトランザクションにする。
 *
 * <ul>
 *   <li>名前の重複は前後の空白を除いた完全一致で判定する。編集では自分自身を除く。判定と保存の間に別の利用者が同じ名前を保存したときは、保存先の一意制約による
 *       {@link DuplicateSpotNameException} をそのまま上げる
 *   <li>メモと観測地点コードの正規化（空白だけなら null）は {@link Spot#register} と {@link Spot#revise} が行う
 *   <li>業務例外はそのまま上げ、技術の例外（{@code SpotStorageException}）は扱わない
 * </ul>
 *
 * <p>Bean は {@code config} で生成する。{@code @Transactional} の代理（CGLIB）のため、クラスと公開メソッドを {@code final} にしない。
 */
@Transactional
public class ManageSpotsService implements ManageSpotsUseCase {

    private final SpotRepository repository;

    public ManageSpotsService(SpotRepository repository) {
        this.repository = Objects.requireNonNull(repository, "repository must not be null");
    }

    @Override
    public SpotId register(SpotDraft draft) {
        requireNameNotUsed(SpotName.of(draft.name()), null);
        Spot spot = Spot.register(SpotId.generate(), draft);
        repository.save(spot);
        return spot.id();
    }

    @Override
    public void update(SpotId id, SpotDraft draft) {
        Spot current = find(id);
        requireNameNotUsed(SpotName.of(draft.name()), id);
        repository.save(current.revise(draft));
    }

    @Override
    public SpotView changeComparisonTarget(SpotId id, boolean comparisonTarget) {
        Spot changed = find(id).withComparisonTarget(comparisonTarget);
        repository.save(changed);
        return changed.toView();
    }

    @Override
    public void delete(SpotId id) {
        if (!repository.deleteById(id)) {
            throw new SpotNotFoundException(id);
        }
    }

    /**
     * {@inheritDoc}
     *
     * <p>入力の検証に通らなかったフォームからも呼ばれるので、例外にしない。
     *
     * <ul>
     *   <li>空（空白だけを含む）なら true。空は入力の検証が指摘するので、重複の指摘を重ねない
     *   <li>長すぎる名前も業務ルールを検査せず（{@link SpotName#restore}）、使われているかだけを判定する
     * </ul>
     */
    @Override
    public boolean isNameAvailable(String name, @Nullable SpotId excluding) {
        if (name == null || name.isBlank()) {
            return true;
        }
        return !repository.existsByName(SpotName.restore(name), excluding);
    }

    private Spot find(SpotId id) {
        return repository.findById(id).orElseThrow(() -> new SpotNotFoundException(id));
    }

    private void requireNameNotUsed(SpotName name, @Nullable SpotId excluding) {
        if (repository.existsByName(name, excluding)) {
            throw new DuplicateSpotNameException(name.value());
        }
    }
}
