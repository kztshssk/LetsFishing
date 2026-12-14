package com.letsfishing.spots.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class SpotNameTest {

    @Test
    void 前後の半角と全角の空白を除く() {
        assertThat(SpotName.of("　 城ヶ島 　").value()).isEqualTo("城ヶ島");
    }

    @Test
    void 間の空白は残す() {
        assertThat(SpotName.of("城ヶ島 西岸").value()).isEqualTo("城ヶ島 西岸");
    }

    @Test
    void コードポイントで50文字までを受け付ける() {
        String name = "🐟".repeat(50);

        assertThat(SpotName.of(name).value()).isEqualTo(name);
        assertThat(SpotName.of("あ".repeat(50)).value()).hasSize(50);
    }

    @Test
    void コードポイントで51文字を拒否する() {
        assertThatIllegalArgumentException().isThrownBy(() -> SpotName.of("🐟".repeat(51)));
        assertThatIllegalArgumentException().isThrownBy(() -> SpotName.of("あ".repeat(51)));
    }

    @Test
    void 空白を除いた後の50文字で数える() {
        assertThat(SpotName.of("　" + "あ".repeat(50) + " ").value()).isEqualTo("あ".repeat(50));
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", " ", "　　", "\t"})
    void 空の名前を拒否する(String name) {
        assertThatIllegalArgumentException().isThrownBy(() -> SpotName.of(name));
        assertThatIllegalArgumentException().isThrownBy(() -> SpotName.restore(name));
    }

    @Test
    void 復元では長さの上限を検査しない() {
        String name = "あ".repeat(51);

        assertThat(SpotName.restore(name).value()).isEqualTo(name);
    }
}
