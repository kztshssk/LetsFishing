package com.letsfishing.conditions;

import com.letsfishing.core.BusinessException;
import org.springframework.modulith.NamedInterface;

/** 条件データの要求の誤り（期間・座標・地点コード）。 */
@NamedInterface("query")
public final class InvalidConditionsQueryException extends BusinessException {

    /** 期間が今日（Asia/Tokyo）より前、または今日から 3 日後より先の日を含む（要件 1.3）。 */
    public static final String OUT_OF_WINDOW = "conditions.out-of-window";

    /** 開始日が終了日より後（要件 1.4）。 */
    public static final String INVALID_PERIOD = "conditions.invalid-period";

    /** 座標が日本周辺の対象範囲の外（要件 1.5）。 */
    public static final String OUT_OF_AREA = "conditions.out-of-area";

    /** 地点コードが英大文字・数字 2 文字の形式に合わない（要件 1.6）。 */
    public static final String INVALID_STATION_CODE = "conditions.invalid-station-code";

    /**
     * @param code エラーコード（このクラスの定数）
     * @param detail 開発者向けの詳細（英語、ログ用）
     */
    public InvalidConditionsQueryException(String code, String detail) {
        super(code, detail);
    }
}
