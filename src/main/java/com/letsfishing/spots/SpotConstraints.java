package com.letsfishing.spots;

/** 釣り場の入力の上限と範囲。入力アダプタの検証とドメインの不変条件で共有する。 */
public final class SpotConstraints {

    /** 名前の最大の長さ（コードポイント）。 */
    public static final int NAME_MAX_LENGTH = 50;

    /** メモの最大の長さ。 */
    public static final int MEMO_MAX_LENGTH = 1000;

    // 検証の注釈（@DecimalMin など）で使うため文字列にする
    public static final String LATITUDE_MIN = "20";
    public static final String LATITUDE_MAX = "46";
    public static final String LONGITUDE_MIN = "122";
    public static final String LONGITUDE_MAX = "154";

    public static final int BEARING_MIN_DEG = 0;
    public static final int BEARING_MAX_DEG = 359;

    /** 潮位観測地点コードの上書きの形式（英数字 2 文字）。 */
    public static final String TIDE_STATION_CODE_PATTERN = "^[A-Za-z0-9]{2}$";

    private SpotConstraints() {}
}
