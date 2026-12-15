package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;
import static org.assertj.core.api.Assertions.withinPercentage;

import com.letsfishing.core.Coordinates;
import org.junit.jupiter.api.Test;

class GeoDistanceTest {

    // 観測地点の座標は気象庁「潮位表掲載地点一覧表（2026年）」の度・分（V3 マイグレーション）を度に換算したもの
    private static final Coordinates WAKKANAI = new Coordinates(45.4, 141 + 41.0 / 60); // WN 稚内 45°24′/141°41′
    private static final Coordinates TOKYO = new Coordinates(35.65, 139 + 46.0 / 60); // TK 東京 35°39′/139°46′
    private static final Coordinates YOKOHAMA = new Coordinates(35.45, 139.65); // QS 横浜 35°27′/139°39′

    // 期待値は国土地理院「距離と方位角の計算」（GRS80 楕円体）の結果。2026-12-15 に次の API で確かめた
    // https://vldb.gsi.go.jp/sokuchi/surveycalc/surveycalc/bl2st_calc.pl?outputType=json&ellipsoid=GRS80
    //   &latitude1=45.4&longitude1=141.683333333&latitude2=35.65&longitude2=139.766666667 → geoLength 1094710.569 m
    //   &latitude1=35.65&longitude1=139.766666667&latitude2=35.45&longitude2=139.65 → geoLength 24582.660 m
    // 球面（半径 6371 km）の大圏距離は楕円体の距離と最大で約 0.5% ずれるため、許容差を 0.5% とする

    @Test
    void 稚内と東京の距離が国土地理院の計算と0点5パーセント以内で一致する() {
        assertThat(GeoDistance.distanceKm(WAKKANAI, TOKYO)).isCloseTo(1094.710569, withinPercentage(0.5));
    }

    @Test
    void 東京と横浜の距離が国土地理院の計算と0点5パーセント以内で一致する() {
        assertThat(GeoDistance.distanceKm(TOKYO, YOKOHAMA)).isCloseTo(24.582660, withinPercentage(0.5));
    }

    @Test
    void 同じ点の距離は0になる() {
        assertThat(GeoDistance.distanceKm(TOKYO, TOKYO)).isEqualTo(0.0);
    }

    @Test
    void 距離は向きによらない() {
        assertThat(GeoDistance.distanceKm(TOKYO, WAKKANAI))
                .isCloseTo(GeoDistance.distanceKm(WAKKANAI, TOKYO), within(1e-9));
    }

    @Test
    void 子午線に沿った緯度1度の距離は地球の半径から求めた弧の長さになる() {
        double expected = GeoDistance.EARTH_RADIUS_KM * Math.toRadians(1.0);

        assertThat(GeoDistance.distanceKm(new Coordinates(35.0, 139.0), new Coordinates(36.0, 139.0)))
                .isCloseTo(expected, within(1e-9));
    }
}
