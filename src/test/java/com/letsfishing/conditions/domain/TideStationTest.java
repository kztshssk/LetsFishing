package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;

import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.core.Coordinates;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class TideStationTest {

    @Test
    void 度分を度に換算する_稚内の45度24分は45点4() {
        // V3 マイグレーションの WN 稚内 45°24′/141°41′
        TideStation station = TideStation.ofDegreesMinutes("WN", "稚内", 45, 24, 141, 41);

        assertThat(station.code()).isEqualTo("WN");
        assertThat(station.name()).isEqualTo("稚内");
        assertThat(station.location().latitude()).isEqualTo(45.4);
        assertThat(station.location().longitude()).isCloseTo(141 + 41.0 / 60, within(1e-12));
    }

    @Test
    void 分が0なら度のまま() {
        TideStation station = TideStation.ofDegreesMinutes("XX", "地点", 35, 0, 140, 0);

        assertThat(station.location()).isEqualTo(new Coordinates(35.0, 140.0));
    }

    @ParameterizedTest
    @CsvSource({"35, 60, 139, 0", "35, -1, 139, 0", "35, 0, 139, 60", "35, 0, 139, -1", "91, 0, 139, 0", "35, 0, 181, 0"
    })
    void 範囲外の度分を拒否する(int latDeg, int latMin, int lonDeg, int lonMin) {
        assertThatThrownBy(() -> TideStation.ofDegreesMinutes("XX", "地点", latDeg, latMin, lonDeg, lonMin))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 指定座標からの距離を付けた公開の型に変える() {
        TideStation station = TideStation.ofDegreesMinutes("TK", "東京", 35, 39, 139, 46);
        Coordinates origin = new Coordinates(35.45, 139.65);

        TideStationRef ref = station.toRef(origin);

        assertThat(ref.code()).isEqualTo("TK");
        assertThat(ref.name()).isEqualTo("東京");
        assertThat(ref.location()).isEqualTo(station.location());
        assertThat(ref.distanceKm()).isEqualTo(GeoDistance.distanceKm(origin, station.location()));
    }
}
