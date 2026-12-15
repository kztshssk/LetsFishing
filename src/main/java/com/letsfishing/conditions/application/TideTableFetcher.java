package com.letsfishing.conditions.application;

import com.letsfishing.conditions.SourceProblem;
import java.time.ZonedDateTime;
import java.util.Objects;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/** 気象庁の潮位表のテキストの取得の出力 port。失敗は例外にせず値で返す（要件 8.2）。接続先は差し替えられる（要件 10.4）。 */
@SecondaryPort
public interface TideTableFetcher {

    /**
     * 1 地点・1 年分の潮位表のテキストを取る。
     *
     * @param stationCode 地点記号
     * @param year 年
     * @return 本文（200）、掲載なし（404）、または失敗の理由
     */
    TideTableFetch fetch(String stationCode, int year);

    /**
     * 潮位表の取得の結果。sealed なので、{@code default} のない switch では 3 つの場合をすべて扱わないとコンパイルできない。
     */
    sealed interface TideTableFetch {

        /**
         * 取得できた（200）。
         *
         * @param text 潮位表のテキスト
         * @param fetchedAt 取得時刻
         */
        record Found(String text, ZonedDateTime fetchedAt) implements TideTableFetch {

            public Found {
                Objects.requireNonNull(text, "text must not be null");
                Objects.requireNonNull(fetchedAt, "fetchedAt must not be null");
            }
        }

        /** 掲載されていない（404）。 */
        record NotPublished() implements TideTableFetch {}

        /**
         * 取得できなかった。
         *
         * @param reason 理由（時間切れ、障害など）
         */
        record Failed(SourceProblem reason) implements TideTableFetch {

            public Failed {
                Objects.requireNonNull(reason, "reason must not be null");
            }
        }
    }
}
