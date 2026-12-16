package com.letsfishing.conditions.domain;

import com.letsfishing.core.Coordinates;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Objects;

/**
 * 予報の保存のキー。緯度・経度を 0.01 度（小数第 2 位）に丸めた値で、近接した座標を同じ地点とみなす（要件 7.1）。
 *
 * <p>値は {@code forecast_cache} の {@code lat_key}・{@code lon_key}（numeric(5,2)）に対応する。等しさを桁数の表し方に左右されないよう、小数 2 桁にそろえて持つ。
 *
 * @param latitudeKey 0.01 度に丸めた緯度
 * @param longitudeKey 0.01 度に丸めた経度
 */
public record ForecastKey(BigDecimal latitudeKey, BigDecimal longitudeKey) {

    private static final int SCALE = 2;

    private static final BigDecimal LATITUDE_LIMIT = BigDecimal.valueOf(90);
    private static final BigDecimal LONGITUDE_LIMIT = BigDecimal.valueOf(180);

    /**
     * @throws IllegalArgumentException 小数第 3 位以下に 0 でない桁があるとき、または地球上の範囲にないとき
     */
    public ForecastKey {
        latitudeKey = normalize(Objects.requireNonNull(latitudeKey, "latitudeKey must not be null"), LATITUDE_LIMIT);
        longitudeKey =
                normalize(Objects.requireNonNull(longitudeKey, "longitudeKey must not be null"), LONGITUDE_LIMIT);
    }

    /**
     * 座標を小数第 2 位に四捨五入してキーにする。ちょうど 0.005 の端数は、符号によらずゼロから遠いほうへ丸める（{@link RoundingMode#HALF_UP}）。
     *
     * <p>{@code double} の 2 進の誤差で丸めが変わらないよう、10 進の表記（{@link BigDecimal#valueOf(double)}）から丸める。
     *
     * @param location 座標（度）
     * @return 丸めた座標のキー
     */
    public static ForecastKey of(Coordinates location) {
        return new ForecastKey(round(location.latitude()), round(location.longitude()));
    }

    private static BigDecimal round(double degrees) {
        return BigDecimal.valueOf(degrees).setScale(SCALE, RoundingMode.HALF_UP);
    }

    private static BigDecimal normalize(BigDecimal value, BigDecimal limit) {
        BigDecimal scaled;
        try {
            scaled = value.setScale(SCALE, RoundingMode.UNNECESSARY);
        } catch (ArithmeticException e) {
            throw new IllegalArgumentException("key must have at most 2 decimal places: " + value, e);
        }
        if (scaled.abs().compareTo(limit) > 0) {
            throw new IllegalArgumentException("key must be between -" + limit + " and " + limit + ": " + value);
        }
        return scaled;
    }
}
