package com.letsfishing.conditions.domain;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * 気象予報の時間別の系列（取得の窓の 4 日分）。外部ソースが値を返さなかった項目は null（要件 2.3）。
 *
 * @param hours 時刻ごとの値（時刻の昇順、重複なし）
 */
public record WeatherSeries(List<Hour> hours) {

    /**
     * @throws IllegalArgumentException 時刻が昇順でないか重なるとき
     */
    public WeatherSeries {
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
     * 1 時間分の気象の値。
     *
     * @param time 時刻（Asia/Tokyo の地方時）
     * @param windSpeedMs 風速（m/s）
     * @param windDirectionDeg 風向（度）
     * @param windGustMs 最大瞬間風速（m/s）
     * @param precipitationMm 降水量（mm）
     * @param weatherCode 天気（WMO 天気コード）
     */
    public record Hour(
            LocalDateTime time,
            @Nullable Double windSpeedMs,
            @Nullable Double windDirectionDeg,
            @Nullable Double windGustMs,
            @Nullable Double precipitationMm,
            @Nullable Integer weatherCode) {

        public Hour {
            Objects.requireNonNull(time, "time must not be null");
        }
    }
}
