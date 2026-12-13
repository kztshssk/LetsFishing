package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import org.junit.jupiter.api.Test;

class SpotTypeTest {

    @Test
    void 種別は堤防と磯とサーフの3つだけで表示言語に依存しない識別子と日本語の表記を持つ() {
        assertThat(SpotType.values())
                .extracting(SpotType::id, SpotType::label)
                .containsExactly(tuple("breakwater", "堤防"), tuple("rocky", "磯"), tuple("surf", "サーフ"));
    }
}
