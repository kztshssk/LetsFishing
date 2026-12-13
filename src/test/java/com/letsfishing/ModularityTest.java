package com.letsfishing;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.modulith.core.ApplicationModule;
import org.springframework.modulith.core.ApplicationModules;

/** Spring Modulith によるモジュールの境界の検査。 */
class ModularityTest {

    static final ApplicationModules MODULES = ApplicationModules.of(LetsFishingApplication.class);

    @Test
    void モジュール間の依存が宣言どおりである() {
        MODULES.verify();
    }

    @Test
    void coreは開いたモジュールでspotsは閉じたモジュールである() {
        ApplicationModule core = MODULES.getModuleByName("core").orElseThrow();
        ApplicationModule spots = MODULES.getModuleByName("spots").orElseThrow();

        assertThat(core.isOpen()).isTrue();
        assertThat(spots.isOpen()).isFalse();
    }
}
