package com.letsfishing.conditions.domain;

import com.letsfishing.core.Coordinates;

/**
 * 2 点間の大圏距離（km、要件 3.2、4.2）。地球を半径 {@link #EARTH_RADIUS_KM} の球とみなし、haversine の式で求める。
 *
 * <p>楕円体（GRS80）で求めた距離とは最大で約 0.5% ずれる。観測地点の選択（上限 50 km）と格子点の警告（5 km）の判定には十分な精度。
 */
public final class GeoDistance {

    /** 地球の平均半径（km）。 */
    public static final double EARTH_RADIUS_KM = 6371.0;

    private GeoDistance() {}

    /**
     * 2 点間の大圏距離。
     *
     * @param from 一方の点
     * @param to もう一方の点
     * @return 距離（km）。0 以上
     */
    public static double distanceKm(Coordinates from, Coordinates to) {
        double lat1 = Math.toRadians(from.latitude());
        double lat2 = Math.toRadians(to.latitude());
        double sinHalfDeltaLat = Math.sin((lat2 - lat1) / 2);
        double sinHalfDeltaLon = Math.sin(Math.toRadians(to.longitude() - from.longitude()) / 2);
        double h =
                sinHalfDeltaLat * sinHalfDeltaLat + Math.cos(lat1) * Math.cos(lat2) * sinHalfDeltaLon * sinHalfDeltaLon;
        // 丸めの誤差で 1 をわずかに超えると asin が NaN になるため抑える
        return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(Math.min(1.0, h)));
    }
}
