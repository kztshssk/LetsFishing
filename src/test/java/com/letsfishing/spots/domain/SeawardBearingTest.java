package com.letsfishing.spots.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class SeawardBearingTest {

    @ParameterizedTest
    @ValueSource(ints = {0, 180, 359})
    void 方位0から359を受け付ける(int deg) {
        assertThat(new SeawardBearing(deg).valueDeg()).isEqualTo(deg);
    }

    @ParameterizedTest
    @ValueSource(ints = {-1, 360})
    void 範囲外の方位を拒否する(int deg) {
        assertThatIllegalArgumentException().isThrownBy(() -> new SeawardBearing(deg));
    }
}
