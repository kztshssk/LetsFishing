package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.TideStation;
import java.util.List;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/**
 * 潮位観測地点マスタの出力 port。座標は度に換算して返す（要件 4.2、4.7）。
 *
 * <p><b>DB の失敗は例外にしない</b>: 観測地点を選べなくても潮汐は代替にでき、要求全体を失敗させない（error-handling.md、要件 8.2）。実装は DB の失敗を捕まえて WARN を
 * 1 回出し、読み出しは「なし」（空の一覧、{@link Optional#empty()}）にする。
 */
@SecondaryPort
public interface TideStationRepository {

    /**
     * すべての観測地点を返す。並び順は約束しない。
     *
     * @return DB の失敗なら空の一覧
     */
    List<TideStation> findAll();

    /**
     * 地点記号で観測地点を返す。
     *
     * @return マスタにない、または DB の失敗なら空
     */
    Optional<TideStation> findByCode(String code);
}
