package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.core.Coordinates;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class NearestStationSelectorTest {

    private static final double MAX_KM = 50.0; // letsfishing.conditions.station-max-distance-km の既定値（要件 4.3）

    private static final Coordinates ORIGIN = new Coordinates(35.0, 139.0);

    /** 指定座標から真北へ km 離れた観測地点（子午線上の大圏距離は 半径 × 緯度差）。 */
    private static TideStation northOf(String code, double km) {
        double latitude = ORIGIN.latitude() + Math.toDegrees(km / GeoDistance.EARTH_RADIUS_KM);
        return new TideStation(code, "地点" + code, new Coordinates(latitude, ORIGIN.longitude()));
    }

    @Test
    void 最も近い観測地点を距離つきで選ぶ() {
        TideStation near = northOf("AA", 10);
        List<TideStation> stations = List.of(northOf("BB", 30), near, northOf("CC", 20));

        Optional<TideStationRef> selected = NearestStationSelector.select(ORIGIN, stations, MAX_KM);

        assertThat(selected).hasValueSatisfying(ref -> {
            assertThat(ref.code()).isEqualTo("AA");
            assertThat(ref.name()).isEqualTo("地点AA");
            assertThat(ref.location()).isEqualTo(near.location());
            assertThat(ref.distanceKm()).isEqualTo(GeoDistance.distanceKm(ORIGIN, near.location()));
        });
    }

    @Test
    void 実際の観測地点から横浜の近くでは横浜を選ぶ() {
        // V3 マイグレーションの度・分（気象庁 2026 年版の一覧表）
        List<TideStation> stations = List.of(
                TideStation.ofDegreesMinutes("WN", "稚内", 45, 24, 141, 41),
                TideStation.ofDegreesMinutes("TK", "東京", 35, 39, 139, 46),
                TideStation.ofDegreesMinutes("QS", "横浜", 35, 27, 139, 39),
                TideStation.ofDegreesMinutes("TT", "館山", 34, 59, 139, 51));

        assertThat(NearestStationSelector.select(new Coordinates(35.44, 139.64), stations, MAX_KM))
                .map(TideStationRef::code)
                .hasValue("QS");
    }

    @Test
    void 上限50キロより少し内側の地点は選ぶ() {
        assertThat(NearestStationSelector.select(ORIGIN, List.of(northOf("AA", 49.9)), MAX_KM))
                .map(TideStationRef::code)
                .hasValue("AA");
    }

    @Test
    void 上限50キロより少し外側の地点しかなければ選ばない() {
        assertThat(NearestStationSelector.select(ORIGIN, List.of(northOf("AA", 50.1)), MAX_KM))
                .isEmpty();
    }

    @Test
    void 上限ちょうどの距離の地点は選ぶ() {
        // 「50 km 以内」（design の潮汐の決め方）、「上限より遠い場合」に使わない（要件 4.3）ので、ちょうどは含む
        TideStation station = northOf("AA", 50);
        double exact = GeoDistance.distanceKm(ORIGIN, station.location());

        assertThat(NearestStationSelector.select(ORIGIN, List.of(station), exact))
                .map(TideStationRef::code)
                .hasValue("AA");
        assertThat(NearestStationSelector.select(ORIGIN, List.of(station), Math.nextDown(exact)))
                .isEmpty();
    }

    @Test
    void 上限は設定値に従う() {
        List<TideStation> stations = List.of(northOf("AA", 60));

        assertThat(NearestStationSelector.select(ORIGIN, stations, 50)).isEmpty();
        assertThat(NearestStationSelector.select(ORIGIN, stations, 70))
                .map(TideStationRef::code)
                .hasValue("AA");
    }

    @Test
    void 観測地点がなければ選ばない() {
        assertThat(NearestStationSelector.select(ORIGIN, List.of(), MAX_KM)).isEmpty();
    }

    @Test
    void 同じ距離なら地点記号の昇順で先の地点を選ぶ() {
        // 同じ座標の 2 地点は必ず同じ距離になる。マスタの読み出し順によらず同じ地点を選ぶ
        TideStation first = northOf("AB", 10);
        TideStation second = new TideStation("ZZ", "地点ZZ", first.location());

        assertThat(NearestStationSelector.select(ORIGIN, List.of(second, first), MAX_KM))
                .map(TideStationRef::code)
                .hasValue("AB");
        assertThat(NearestStationSelector.select(ORIGIN, List.of(first, second), MAX_KM))
                .map(TideStationRef::code)
                .hasValue("AB");
    }

    @ParameterizedTest
    @ValueSource(doubles = {0.0, -1.0, Double.NaN, Double.POSITIVE_INFINITY})
    void 上限が正の有限の数でなければ拒否する(double maxDistanceKm) {
        assertThatThrownBy(() -> NearestStationSelector.select(ORIGIN, List.of(), maxDistanceKm))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
