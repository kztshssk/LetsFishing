package com.letsfishing.spots;

import java.util.List;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.PrimaryPort;
import org.springframework.modulith.NamedInterface;

/**
 * 釣り場の読み取りの入力 port。他のモジュールと自分の画面に、釣り場を読み取り専用で提供する。
 *
 * <p>結果は常に名前順で、返すリストは変更できない。要求ごとに保存先から読み、アプリのメモリにキャッシュしない。観測地点コードの実在の確認や最寄りの地点の選択は行わない。
 */
@PrimaryPort
@NamedInterface("query") // 他のモジュールに渡すのはこの型と SpotView、SpotId、SpotType だけ
public interface FindSpotsUseCase {

    /** すべての釣り場を名前順で返す。0件なら空のリスト。 */
    List<SpotView> findAll();

    /** 比較対象フラグが有効な釣り場だけを、findAll と同じ順で返す。 */
    List<SpotView> findComparisonTargets();

    /** 該当がなければ Optional.empty() を返す（例外にしない）。 */
    Optional<SpotView> findById(SpotId id);
}
