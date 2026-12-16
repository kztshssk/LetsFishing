package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.TideStation;
import java.util.List;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/**
 * 潮位観測地点マスタの出力 port。座標は度に換算して返す（要件 4.2、4.7）。
 *
 * <p><b>DB の失敗は例外にしない</b>: 観測地点を選べなくても潮汐は代替にでき、要求全体を失敗させない（error-handling.md、要件 8.2）。実装は DB の失敗を捕まえて WARN を
 * 1 回出し、読み出しは「なし」（{@link Optional#empty()}）にする。
 *
 * <p>{@link #findAll()} は、DB の失敗（{@link Optional#empty()}）と上限距離の内に地点がないこと（空でない一覧から選べない）を区別できるよう {@link Optional}
 * で返す。区別できないと、潮汐の代替の理由が {@code UPSTREAM_ERROR} か {@code NO_STATION_NEARBY} か決まらない（要件 5.2）。
 */
@SecondaryPort
public interface TideStationRepository {

    /**
     * すべての観測地点を返す。並び順は約束しない。
     *
     * @return 全件の一覧（マスタが空なら空の一覧）。DB の失敗なら {@link Optional#empty()}
     */
    Optional<List<TideStation>> findAll();

    /**
     * 地点記号で観測地点を返す。
     *
     * <p>マスタにないことと DB の失敗は区別しない。どちらでも、指定の地点コードは名称・座標なしでそのまま使う（design「エラー処理」）。
     *
     * @return マスタにない、または DB の失敗なら空
     */
    Optional<TideStation> findByCode(String code);
}
