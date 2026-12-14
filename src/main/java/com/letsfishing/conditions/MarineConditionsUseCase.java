package com.letsfishing.conditions;

import java.util.List;
import org.jmolecules.architecture.hexagonal.PrimaryPort;
import org.springframework.modulith.NamedInterface;

/**
 * 釣り場の条件データの入力 port。呼び出し元に、座標と期間の条件データ（気象・波・潮汐・日の出入り・潮回り）と出典の一覧を提供する。
 *
 * <p>外部ソースの障害では例外を投げず、結果の取得状態（{@link SourceStatuses}）で知らせる。結果は不変の {@code record} と変更できない
 * {@code List} で返す。釣り場の登録情報は参照せず、引数の座標・期間・地点コードだけを使う。
 */
@PrimaryPort
@NamedInterface("query")
public interface MarineConditionsUseCase {

    /**
     * 期間内の各日の時間別・日別の条件データを返す。
     *
     * @throws InvalidConditionsQueryException 期間・座標・地点コードが不正
     */
    MarineConditions get(ConditionsQuery query);

    /** 本機能が使い得るすべてのソースの出典（要件 9.4）。 */
    List<Attribution> attributions();
}
