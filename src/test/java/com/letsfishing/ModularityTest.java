package com.letsfishing;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import com.tngtech.archunit.core.domain.JavaClass;
import org.junit.jupiter.api.Test;
import org.springframework.modulith.core.ApplicationModule;
import org.springframework.modulith.core.ApplicationModules;
import org.springframework.modulith.core.NamedInterface;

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

    @Test
    void spotsの名前付きインターフェースqueryは読み取りの4つの型だけを含む() {
        ApplicationModule spots = MODULES.getModuleByName("spots").orElseThrow();

        NamedInterface query = spots.getNamedInterfaces().getByName("query").orElseThrow();

        assertThat(query.asJavaClasses().map(JavaClass::getName).distinct())
                .containsExactlyInAnyOrder(
                        FindSpotsUseCase.class.getName(),
                        SpotView.class.getName(),
                        SpotId.class.getName(),
                        SpotType.class.getName());
    }
}
