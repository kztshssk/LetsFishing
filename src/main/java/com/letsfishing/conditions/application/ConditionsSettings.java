package com.letsfishing.conditions.application;

import java.time.Duration;
import java.util.Objects;

/**
 * ユースケースが使う設定値。{@code config} で {@code letsfishing.conditions.*} から作って渡す（値の検証は起動時に済んでいる）。
 *
 * @param forecastTtl 気象・波の予報の保存期間（要件 7.2）
 * @param staleAllowance 再取得に失敗したとき、保存期間切れの予報を使ってよい期間（要件 7.6）
 * @param failureBackoff 取得に失敗した後、同じソースに問い合わせを控える期間
 * @param tideNotFoundTtl 潮位表が掲載されていないことを記録しておく期間（要件 7.5）
 * @param waveGridWarningDistanceKm 波の格子点を遠方とみなす距離（km、要件 3.3）
 * @param stationMaxDistanceKm 最寄りの潮位観測地点として選ぶ上限の距離（km、要件 4.3）
 */
public record ConditionsSettings(
        Duration forecastTtl,
        Duration staleAllowance,
        Duration failureBackoff,
        Duration tideNotFoundTtl,
        double waveGridWarningDistanceKm,
        double stationMaxDistanceKm) {

    public ConditionsSettings {
        Objects.requireNonNull(forecastTtl, "forecastTtl must not be null");
        Objects.requireNonNull(staleAllowance, "staleAllowance must not be null");
        Objects.requireNonNull(failureBackoff, "failureBackoff must not be null");
        Objects.requireNonNull(tideNotFoundTtl, "tideNotFoundTtl must not be null");
    }
}
