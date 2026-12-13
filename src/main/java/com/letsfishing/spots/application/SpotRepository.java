package com.letsfishing.spots.application;

import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotStorageException;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotName;
import java.util.List;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.SecondaryPort;
import org.jspecify.annotations.Nullable;

/** 釣り場の保存先の出力 port。保存・読み出し・削除を行い、技術の例外をこの約束の例外に変える。 */
@SecondaryPort
public interface SpotRepository {

    /** すべての釣り場を返す。並び順は約束しない。 */
    List<Spot> findAll();

    /** 識別子で釣り場を返す。なければ {@link Optional#empty()}。 */
    Optional<Spot> findById(SpotId id);

    /**
     * 同じ名前の釣り場があるかを返す。
     *
     * @param excluding 判定から除く釣り場（編集中の自分）。除かないなら null
     */
    boolean existsByName(SpotName name, @Nullable SpotId excluding);

    /**
     * 新規なら追加、既存なら上書きする。
     *
     * @throws DuplicateSpotNameException 一意制約の違反
     * @throws SpotStorageException その他の保存の失敗
     */
    void save(Spot spot);

    /** 削除したら true、対象がなければ false。 */
    boolean deleteById(SpotId id);
}
