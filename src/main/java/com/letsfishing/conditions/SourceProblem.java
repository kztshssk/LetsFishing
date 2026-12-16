package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 欠損・代替・古いデータの理由。 */
@NamedInterface("query")
public enum SourceProblem {
    /** 外部の障害: 時間切れ。 */
    TIMEOUT,
    /** 外部の障害: 利用上限（429）。 */
    RATE_LIMITED,
    /** 外部の障害: 5xx や接続の失敗など。 */
    UPSTREAM_ERROR,
    /** 外部の障害: 想定外の形式。 */
    MALFORMED_RESPONSE,
    /** 失敗の直後で問い合わせを控えた。 */
    BACKING_OFF,
    /** 潮位表を使えない: 上限距離の内に観測地点がない。 */
    NO_STATION_NEARBY,
    /** 潮位表を使えない: 潮位表が掲載されていない。 */
    NOT_PUBLISHED,
    /** 潮位表を使えない: 潮位表に期間の一部しかない。 */
    INCOMPLETE_TABLE
}
