package com.letsfishing.core.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Clock;
import java.time.ZoneId;
import org.junit.jupiter.api.Test;

class CoreConfigTest {

    @Test
    void Asia_Tokyoのシステム時計を提供する() {
        Clock clock = new CoreConfig().clock();

        assertThat(clock.getZone()).isEqualTo(ZoneId.of("Asia/Tokyo"));
    }
}
