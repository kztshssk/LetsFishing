package com.letsfishing.conditions.domain;

import com.letsfishing.core.Coordinates;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * 海洋予報の時間別の系列（取得の窓の 4 日分）。波・うねりと海面高度を持つ。外部ソースが値を返さなかった項目は null（要件 3.4）。
 *
 * @param gridPoint 海洋予報が実際に値を返した格子点（応答の {@code latitude}・{@code longitude}）
 * @param hours 時刻ごとの値（時刻の昇順、重複なし）
 */
public record MarineSeries(Coordinates gridPoint, List<Hour> hours) {

    /**
     * @throws IllegalArgumentException 時刻が昇順でないか重なるとき
     */
    public MarineSeries {
        Objects.requireNonNull(gridPoint, "gridPoint must not be null");
        hours = List.copyOf(hours);
        for (int i = 1; i < hours.size(); i++) {
            if (!hours.get(i - 1).time().isBefore(hours.get(i).time())) {
                throw new IllegalArgumentException("hours must be in strictly ascending order of time: "
                        + hours.get(i - 1).time() + " then " + hours.get(i).time());
            }
        }
    }

    /**
     * その時刻の値。
     *
     * @param time 時刻（Asia/Tokyo の地方時）
     * @return 系列になければ空
     */
    public Optional<Hour> at(LocalDateTime time) {
        return hours.stream().filter(hour -> hour.time().equals(time)).findFirst();
    }

    /**
     * 1 時間分の海洋の値。
     *
     * @param time 時刻（Asia/Tokyo の地方時）
     * @param waveHeightM 有義波高（m）
     * @param waveDirectionDeg 波向（度）
     * @param wavePeriodS 波の周期（秒）
     * @param swellWaveHeightM うねりの波高（m）
     * @param swellWaveDirectionDeg うねりの波向（度）
     * @param swellWavePeriodS うねりの周期（秒）
     * @param seaLevelHeightMslM 平均海面からの海面高度（m、{@code sea_level_height_msl}）。代替の潮位に使う
     */
    public record Hour(
            LocalDateTime time,
            @Nullable Double waveHeightM,
            @Nullable Double waveDirectionDeg,
            @Nullable Double wavePeriodS,
            @Nullable Double swellWaveHeightM,
            @Nullable Double swellWaveDirectionDeg,
            @Nullable Double swellWavePeriodS,
            @Nullable Double seaLevelHeightMslM) {

        public Hour {
            Objects.requireNonNull(time, "time must not be null");
        }
    }
}
