package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.core.Coordinates;
import java.util.Objects;

/**
 * 潮位観測地点マスタの 1 件（要件 4.2、4.7）。
 *
 * <p>マスタは気象庁の一覧表の表記どおりの度・分で保存している。{@link #ofDegreesMinutes} で度に換算して作る。
 *
 * @param code 地点記号
 * @param name 地点名
 * @param location 緯度・経度（度）
 */
public record TideStation(String code, String name, Coordinates location) {

    public TideStation {
        Objects.requireNonNull(code, "code must not be null");
        Objects.requireNonNull(name, "name must not be null");
        Objects.requireNonNull(location, "location must not be null");
    }

    /**
     * 度・分の緯度・経度から作る（例: 45°24′ → 45.4 度）。
     *
     * @param code 地点記号
     * @param name 地点名
     * @param latitudeDegrees 緯度の度
     * @param latitudeMinutes 緯度の分（0〜59）
     * @param longitudeDegrees 経度の度
     * @param longitudeMinutes 経度の分（0〜59）
     * @throws IllegalArgumentException 分が 0〜59 でないとき、または換算した座標が地球上の範囲にないとき
     */
    public static TideStation ofDegreesMinutes(
            String code,
            String name,
            int latitudeDegrees,
            int latitudeMinutes,
            int longitudeDegrees,
            int longitudeMinutes) {
        return new TideStation(
                code,
                name,
                new Coordinates(
                        toDegrees(latitudeDegrees, latitudeMinutes), toDegrees(longitudeDegrees, longitudeMinutes)));
    }

    /**
     * 公開の型に変える。
     *
     * @param origin 距離の起点（要求の座標）
     * @return 地点記号・名称・座標と、起点からの大圏距離（km）
     */
    public TideStationRef toRef(Coordinates origin) {
        return new TideStationRef(code, name, location, GeoDistance.distanceKm(origin, location));
    }

    private static double toDegrees(int degrees, int minutes) {
        if (minutes < 0 || minutes > 59) {
            throw new IllegalArgumentException("minutes must be between 0 and 59: " + minutes);
        }
        return degrees + minutes / 60.0;
    }
}
