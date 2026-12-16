package com.letsfishing.conditions;

import java.time.ZonedDateTime;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 1 時間ごとの条件データ。外部ソースが値を返さなかった項目は null（0 や番兵値で代用しない）。
 *
 * @param time 時刻（Asia/Tokyo）
 * @param windSpeedMs 風速（m/s）
 * @param windDirectionDeg 風向（度）。風が吹いてくる方位
 * @param windGustMs 最大瞬間風速（m/s）
 * @param precipitationMm 降水量（mm）
 * @param weatherCode 天気（WMO 天気コード）
 * @param waveHeightM 有義波高（m）
 * @param waveDirectionDeg 波向（度）
 * @param wavePeriodS 波の周期（秒）
 * @param swellWaveHeightM うねりの波高（m）
 * @param swellWaveDirectionDeg うねりの波向（度）
 * @param swellWavePeriodS うねりの周期（秒）
 * @param tideCm 潮位（cm）。基準面は {@link TideInfo#datum()}
 */
@NamedInterface("query")
public record HourlyConditions(
        ZonedDateTime time,
        @Nullable Double windSpeedMs,
        @Nullable Double windDirectionDeg,
        @Nullable Double windGustMs,
        @Nullable Double precipitationMm,
        @Nullable Integer weatherCode,
        @Nullable Double waveHeightM,
        @Nullable Double waveDirectionDeg,
        @Nullable Double wavePeriodS,
        @Nullable Double swellWaveHeightM,
        @Nullable Double swellWaveDirectionDeg,
        @Nullable Double swellWavePeriodS,
        @Nullable Double tideCm) {}
