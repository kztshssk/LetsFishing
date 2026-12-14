package com.letsfishing;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.conditions.Attribution;
import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.DailyConditions;
import com.letsfishing.conditions.HourlyConditions;
import com.letsfishing.conditions.InvalidConditionsQueryException;
import com.letsfishing.conditions.MarineConditions;
import com.letsfishing.conditions.MarineConditionsUseCase;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.SourceStatuses;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideDatum;
import com.letsfishing.conditions.TideEvent;
import com.letsfishing.conditions.TideInfo;
import com.letsfishing.conditions.TidePhase;
import com.letsfishing.conditions.TideSource;
import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.conditions.WaveGrid;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import com.tngtech.archunit.core.domain.JavaClass;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.modulith.core.ApplicationModule;
import org.springframework.modulith.core.ApplicationModuleInformation;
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

    /** conditions の公開 API は、すべて名前付きインターフェース query として他のモジュールに渡す。 */
    @Test
    void conditionsの名前付きインターフェースqueryは公開APIの19の型だけを含む() {
        ApplicationModule conditions = MODULES.getModuleByName("conditions").orElseThrow();

        NamedInterface query =
                conditions.getNamedInterfaces().getByName("query").orElseThrow();

        assertThat(query.asJavaClasses().map(JavaClass::getName).distinct())
                .containsExactlyInAnyOrder(
                        MarineConditionsUseCase.class.getName(),
                        ConditionsQuery.class.getName(),
                        MarineConditions.class.getName(),
                        HourlyConditions.class.getName(),
                        DailyConditions.class.getName(),
                        TideEvent.class.getName(),
                        TidePhase.class.getName(),
                        SourceStatuses.class.getName(),
                        SourceStatus.class.getName(),
                        SourceState.class.getName(),
                        SourceProblem.class.getName(),
                        WaveGrid.class.getName(),
                        TideInfo.class.getName(),
                        TideSource.class.getName(),
                        TideDatum.class.getName(),
                        TideStationRef.class.getName(),
                        StationSelection.class.getName(),
                        Attribution.class.getName(),
                        InvalidConditionsQueryException.class.getName());
    }

    /** conditions は core だけに依存し、spots には依存しない（marine-conditions 要件 1.7）。 */
    @Test
    void conditionsはcoreだけを許可しspotsに依存しない() {
        ApplicationModule conditions = MODULES.getModuleByName("conditions").orElseThrow();
        ApplicationModule spots = MODULES.getModuleByName("spots").orElseThrow();

        assertThat(declaredDependencies(conditions)).containsExactly("core");
        assertThat(conditions.isOpen()).isFalse();
        assertThat(conditions.getDirectDependencies(MODULES).contains(spots)).isFalse();
    }

    /**
     * Spring Modulith 2.1 では、名前付きでない直下の型（{@code ManageSpotsUseCase} など）が「名前なしのインターフェース」として公開されたまま残る。
     * {@code allowedDependencies} を宣言しないモジュールや {@code "spots"} と宣言したモジュールは書き込み側にも依存できてしまうので、宣言そのものを検査する。
     */
    @Test
    void core以外のすべてのモジュールが許可する依存を明示しspotsへはqueryだけに依存する() {
        assertThat(MODULES.stream()
                        .filter(module -> !module.getIdentifier().toString().equals("core")))
                .isNotEmpty()
                .allSatisfy(module -> {
                    String name = module.getIdentifier().toString();
                    List<String> declared = declaredDependencies(module);

                    assertThat(declared)
                            .as("%s は @ApplicationModule(allowedDependencies = ...) を明示する", name)
                            .doesNotContain(org.springframework.modulith.ApplicationModule.OPEN_TOKEN);
                    if (!name.equals("spots")) {
                        assertThat(declared)
                                .as("%s から spots への依存は spots::query だけにする", name)
                                .filteredOn(
                                        dependency -> dependency.equals("spots") || dependency.startsWith("spots::"))
                                .allMatch(dependency -> dependency.equals("spots::query"));
                    }
                });
    }

    /** モジュールの基底パッケージ（package-info）に宣言した許可する依存。空白を除いて {@code "spots::query"} の形に揃える。宣言がなければ OPEN_TOKEN だけになる。 */
    private static List<String> declaredDependencies(ApplicationModule module) {
        return ApplicationModuleInformation.of(module.getBasePackage()).getDeclaredDependencies().stream()
                .map(dependency -> dependency.replaceAll("\\s", ""))
                .toList();
    }
}
