package com.letsfishing.core;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.ZoneId;
import org.junit.jupiter.api.Test;

class AppTimeTest {

    @Test
    void 時刻の基準はAsia_Tokyoになる() {
        assertThat(AppTime.ZONE).isEqualTo(ZoneId.of("Asia/Tokyo"));
    }
}
