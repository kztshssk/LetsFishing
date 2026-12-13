package com.letsfishing.spots;

import org.jmolecules.architecture.hexagonal.PrimaryPort;
import org.jspecify.annotations.Nullable;

/**
 * 釣り場の書き込みの入力 port。登録・編集・比較対象の切り替え・削除と、名前の使用可否の判定を行う。
 *
 * <p>名前付きインターフェース {@code spots::query} に含めない。使うのは {@code spots} の中の入力アダプタだけ。
 */
@PrimaryPort
public interface ManageSpotsUseCase {

    /**
     * 釣り場を登録する。
     *
     * @throws DuplicateSpotNameException 名前が重複している
     * @throws SpotStorageException 保存先の障害
     */
    SpotId register(SpotDraft draft);

    /**
     * 釣り場を編集する。
     *
     * @throws SpotNotFoundException 対象がない
     * @throws DuplicateSpotNameException 名前が重複している（自分自身は除く）
     * @throws SpotStorageException 保存先の障害
     */
    void update(SpotId id, SpotDraft draft);

    /**
     * 比較対象フラグを切り替える。
     *
     * @throws SpotNotFoundException 対象がない
     */
    SpotView changeComparisonTarget(SpotId id, boolean comparisonTarget);

    /**
     * 釣り場を削除する。
     *
     * @throws SpotNotFoundException 対象がない
     */
    void delete(SpotId id);

    /**
     * 前後の空白を除いた名前が、excluding 以外の釣り場で使われていなければ true。
     *
     * <p>入力の誤りがあるフォームからも呼ばれるため、例外を投げない。null や空白だけの名前は true（空の名前は入力の検証でエラーになる）、
     * 上限を超える長さの名前も使われているかどうかだけを判定する。
     */
    boolean isNameAvailable(String name, @Nullable SpotId excluding);
}
