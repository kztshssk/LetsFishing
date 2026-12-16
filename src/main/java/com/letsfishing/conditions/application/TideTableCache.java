package com.letsfishing.conditions.application;

import java.time.ZonedDateTime;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/**
 * 潮位表の保存と読み出し、掲載なしと失敗の記録の出力 port。地点・年ごとに 1 件を持ち、書き込みは上書きする（要件 7.4、7.5、7.7）。
 *
 * <p><b>DB の失敗は例外にしない</b>: キャッシュは作り直せるデータなので、DB の失敗で要求全体を失敗させない（error-handling.md、要件 8.2）。実装は DB
 * の失敗を捕まえて WARN を 1 回出し、読み出しは「なし」（{@link Optional#empty()}）、書き込みは何もしない。
 */
@SecondaryPort
public interface TideTableCache {

    /**
     * 地点・年の最後の記録（本文・掲載なし・失敗）を返す。
     *
     * @return 記録がない、または DB の失敗なら空
     */
    Optional<CachedTideTable> find(String stationCode, int year);

    /** 潮位表の本文を保存する。DB の失敗なら何もしない。 */
    void saveFound(String stationCode, int year, String text, ZonedDateTime fetchedAt);

    /** 潮位表が掲載されていないこと（404）を記録する。DB の失敗なら何もしない。 */
    void saveNotPublished(String stationCode, int year, ZonedDateTime checkedAt);

    /** 取得の失敗を記録する。DB の失敗なら何もしない。 */
    void recordFailure(String stationCode, int year, ZonedDateTime failedAt);
}
