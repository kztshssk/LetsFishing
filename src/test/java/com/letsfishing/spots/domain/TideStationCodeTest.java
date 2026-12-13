package com.letsfishing.spots.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class TideStationCodeTest {

    @Test
    void 英小文字を英大文字に揃える() {
        assertThat(TideStationCode.of("ab").value()).isEqualTo("AB");
    }

    @Test
    void 前後の全角と半角の空白を除く() {
        assertThat(TideStationCode.of("　 q1 ").value()).isEqualTo("Q1");
    }

    @Test
    void 実在しないコードでも形式が正しければ受け付ける() {
        assertThat(TideStationCode.of("ZZ").value()).isEqualTo("ZZ");
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", "a", "abc", "a-", "あい", "ＡＢ"})
    void 英数字2文字でない値を拒否する(String code) {
        assertThatIllegalArgumentException().isThrownBy(() -> TideStationCode.of(code));
    }

    @Test
    void 復元では英大文字2文字を受け付ける() {
        assertThat(TideStationCode.restore("TK").value()).isEqualTo("TK");
        assertThat(TideStationCode.restore("Q1").value()).isEqualTo("Q1");
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"tk", " TK", "T", "TKY", "T-"})
    void 復元では揃えられていない値を拒否する(String code) {
        assertThatIllegalArgumentException().isThrownBy(() -> TideStationCode.restore(code));
    }
}
