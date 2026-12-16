package com.letsfishing.conditions.config;

import com.letsfishing.conditions.application.ConditionsSettings;
import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import java.time.Duration;
import org.hibernate.validator.constraints.URL;
import org.hibernate.validator.constraints.time.DurationMax;
import org.hibernate.validator.constraints.time.DurationMin;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;
import org.springframework.validation.annotation.Validated;

/**
 * 条件データの設定（{@code letsfishing.conditions.*}）。誤りがあれば起動を失敗させる（error-handling.md「設定の誤りは起動時に止める」）。
 *
 * @param forecastTtl 気象・波の予報の保存期間。1 時間以上 3 時間以下（要件 7.2）
 * @param staleAllowance 再取得に失敗したとき、保存期間切れの予報を使ってよい期間。保存期間より長い（要件 7.6）
 * @param failureBackoff 取得に失敗した後、同じソースに問い合わせを控える期間
 * @param tideNotFoundTtl 潮位表が掲載されていないことを記録しておく期間（要件 7.5）
 * @param waveGridWarningDistanceKm 波の格子点を遠方とみなす距離（km、要件 3.3）
 * @param stationMaxDistanceKm 最寄りの潮位観測地点として選ぶ上限の距離（km、要件 4.3）
 * @param httpTimeout 外部 API の接続と読み取りの時間切れ（要件 8.3）
 * @param weatherBaseUrl Open-Meteo の気象予報の接続先。テストでは差し替える（要件 10.4）
 * @param marineBaseUrl Open-Meteo の海洋予報の接続先（要件 10.4）
 * @param jmaBaseUrl 気象庁の潮位表の接続先（要件 10.4）
 */
@Validated
@ConfigurationProperties("letsfishing.conditions")
public record ConditionsProperties(
        @DefaultValue("2h") @NotNull @DurationMin(hours = 1) @DurationMax(hours = 3)
        Duration forecastTtl,

        @DefaultValue("12h") @NotNull Duration staleAllowance,

        @DefaultValue("5m") @NotNull @DurationMin(inclusive = false)
        Duration failureBackoff,

        @DefaultValue("24h") @NotNull @DurationMin(inclusive = false)
        Duration tideNotFoundTtl,

        @DefaultValue("5") @Positive double waveGridWarningDistanceKm,

        @DefaultValue("50") @Positive double stationMaxDistanceKm,

        @DefaultValue("10s") @NotNull @DurationMin(inclusive = false)
        Duration httpTimeout,

        @DefaultValue("https://api.open-meteo.com") @NotBlank @URL(regexp = HTTP_URL)
        String weatherBaseUrl,

        @DefaultValue("https://marine-api.open-meteo.com") @NotBlank @URL(regexp = HTTP_URL)
        String marineBaseUrl,

        @DefaultValue("https://www.data.jma.go.jp") @NotBlank @URL(regexp = HTTP_URL)
        String jmaBaseUrl) {

    /** 接続先は http か https の絶対 URL に限る。 */
    private static final String HTTP_URL = "https?://.+";

    /** 許容期間は保存期間より長い（同じか短いと、古い予報を使う余地がない）。どちらかが未設定なら、その項目の検証に任せる。 */
    @AssertTrue(message = "stale-allowance must be longer than forecast-ttl")
    public boolean isStaleAllowanceLongerThanForecastTtl() {
        return forecastTtl == null || staleAllowance == null || staleAllowance.compareTo(forecastTtl) > 0;
    }

    /** ユースケースに渡す素の Java の設定値に変える。時間切れと接続先はアダプタの組み立てだけで使うので含めない。 */
    public ConditionsSettings toSettings() {
        return new ConditionsSettings(
                forecastTtl,
                staleAllowance,
                failureBackoff,
                tideNotFoundTtl,
                waveGridWarningDistanceKm,
                stationMaxDistanceKm);
    }
}
