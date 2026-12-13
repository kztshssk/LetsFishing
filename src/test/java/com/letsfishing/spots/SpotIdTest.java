package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;
import static org.assertj.core.api.Assertions.assertThatNullPointerException;

import java.util.UUID;
import org.junit.jupiter.api.Test;

class SpotIdTest {

    @Test
    void UUIDの文字列を読み取れる() {
        String text = "3f2504e0-4f89-41d3-9a0c-0305e82c3301";

        SpotId id = SpotId.parse(text);

        assertThat(id.value()).isEqualTo(UUID.fromString(text));
        assertThat(id).isEqualTo(new SpotId(UUID.fromString(text)));
    }

    @Test
    void 形式が誤った文字列はIllegalArgumentExceptionになる() {
        assertThatIllegalArgumentException().isThrownBy(() -> SpotId.parse("not-a-uuid"));
        assertThatIllegalArgumentException().isThrownBy(() -> SpotId.parse(""));
        assertThatIllegalArgumentException().isThrownBy(() -> SpotId.parse(null));
    }

    @Test
    void 生成するたびに異なる識別子になる() {
        SpotId first = SpotId.generate();
        SpotId second = SpotId.generate();

        assertThat(first.value()).isNotNull();
        assertThat(first).isNotEqualTo(second);
    }

    @Test
    void 値のない識別子は作れない() {
        assertThatNullPointerException().isThrownBy(() -> new SpotId(null));
    }
}
