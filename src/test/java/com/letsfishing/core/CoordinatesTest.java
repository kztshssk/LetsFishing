package com.letsfishing.core;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class CoordinatesTest {

    @ParameterizedTest
    @CsvSource({"90, 180", "-90, -180", "0, 0", "35.6812, 139.7671"})
    void 地球上の範囲の緯度と経度を受け付ける(double latitude, double longitude) {
        Coordinates coordinates = new Coordinates(latitude, longitude);

        assertThat(coordinates.latitude()).isEqualTo(latitude);
        assertThat(coordinates.longitude()).isEqualTo(longitude);
    }

    @ParameterizedTest
    @CsvSource({"90.0001, 0", "-90.0001, 0"})
    void 範囲外の緯度を拒否する(double latitude, double longitude) {
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(latitude, longitude));
    }

    @ParameterizedTest
    @CsvSource({"0, 180.0001", "0, -180.0001"})
    void 範囲外の経度を拒否する(double latitude, double longitude) {
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(latitude, longitude));
    }

    @Test
    void 数ではない値と無限大を拒否する() {
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(Double.NaN, 0));
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(0, Double.NaN));
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(Double.POSITIVE_INFINITY, 0));
        assertThatIllegalArgumentException().isThrownBy(() -> new Coordinates(0, Double.NEGATIVE_INFINITY));
    }
}
