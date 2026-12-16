package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class ForecastKeyTest {

    @ParameterizedTest
    @CsvSource({
        // 小数第 3 位で四捨五入する（ちょうど 0.005 はゼロから遠いほうへ）
        "34.92, 139.83, 34.92, 139.83",
        "34.9249, 139.8349, 34.92, 139.83",
        "34.925, 139.835, 34.93, 139.84",
        "34.9251, 139.8351, 34.93, 139.84",
        "35.6812, 139.7671, 35.68, 139.77",
        "34.999, 139.995, 35.00, 140.00",
        "20, 122, 20.00, 122.00",
        "46, 154, 46.00, 154.00",
        // 負の値も絶対値で四捨五入する（HALF_UP）
        "-34.925, -139.835, -34.93, -139.84",
        "-34.924, -139.834, -34.92, -139.83",
        "-90, -180, -90.00, -180.00",
        "90, 180, 90.00, 180.00"
    })
    void 座標を小数第2位に丸める(double latitude, double longitude, String latitudeKey, String longitudeKey) {
        ForecastKey key = ForecastKey.of(new Coordinates(latitude, longitude));

        assertThat(key.latitudeKey()).isEqualTo(new BigDecimal(latitudeKey));
        assertThat(key.longitudeKey()).isEqualTo(new BigDecimal(longitudeKey));
    }

    @Test
    void 近接した座標は同じキーになる() {
        ForecastKey a = ForecastKey.of(new Coordinates(34.9201, 139.8301));
        ForecastKey b = ForecastKey.of(new Coordinates(34.9249, 139.8349));
        ForecastKey c = ForecastKey.of(new Coordinates(34.9150, 139.8250));

        assertThat(a).isEqualTo(b).isEqualTo(c).hasSameHashCodeAs(b);
    }

    @Test
    void 丸めた値が変われば別のキーになる() {
        assertThat(ForecastKey.of(new Coordinates(34.9249, 139.83)))
                .isNotEqualTo(ForecastKey.of(new Coordinates(34.925, 139.83)));
    }

    @Test
    void 保存の列の値から作ると小数2桁にそろう() {
        // numeric(5,2) から読んだ値は、桁数の表し方が違っても同じキーになる
        ForecastKey fromColumns = new ForecastKey(new BigDecimal("34.9"), new BigDecimal("139.830"));

        assertThat(fromColumns).isEqualTo(ForecastKey.of(new Coordinates(34.90, 139.83)));
        assertThat(fromColumns.latitudeKey().scale()).isEqualTo(2);
        assertThat(fromColumns.longitudeKey().scale()).isEqualTo(2);
    }

    @Test
    void 小数第3位以下を持つ値や地球上の範囲にない値はキーにしない() {
        assertThatThrownBy(() -> new ForecastKey(new BigDecimal("34.925"), new BigDecimal("139.83")))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ForecastKey(new BigDecimal("90.01"), new BigDecimal("139.83")))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ForecastKey(new BigDecimal("34.92"), new BigDecimal("-180.01")))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
