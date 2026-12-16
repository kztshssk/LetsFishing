package com.letsfishing.conditions.domain;

/**
 * 予報の種類。値は {@code forecast_cache.kind} の CHECK（V2）と一致させる。
 */
public enum ForecastKind {
    /** 気象予報（風・降水・天気）。 */
    WEATHER,
    /** 海洋予報（波・うねり・海面高度）。 */
    MARINE
}
