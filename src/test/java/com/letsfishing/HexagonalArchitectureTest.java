package com.letsfishing;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.classes;
import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

import com.tngtech.archunit.core.domain.Dependency;
import com.tngtech.archunit.core.domain.JavaClass;
import com.tngtech.archunit.core.importer.ImportOption;
import com.tngtech.archunit.junit.AnalyzeClasses;
import com.tngtech.archunit.junit.ArchTest;
import com.tngtech.archunit.lang.ArchCondition;
import com.tngtech.archunit.lang.ArchRule;
import com.tngtech.archunit.lang.ConditionEvents;
import com.tngtech.archunit.lang.SimpleConditionEvent;
import java.util.Optional;
import org.jmolecules.archunit.JMoleculesArchitectureRules;

/**
 * jMolecules + ArchUnit による規約の検査（steering の architecture.md「規約の検査」）。
 *
 * <p>どのルールも、後から追加するモジュールにそのまま効くように、モジュール名を固定せずに書く。
 */
@AnalyzeClasses(packages = HexagonalArchitectureTest.BASE_PACKAGE, importOptions = ImportOption.DoNotIncludeTests.class)
class HexagonalArchitectureTest {

    static final String BASE_PACKAGE = "com.letsfishing";

    /** 機能モジュールではない共有の土台。どのモジュールからも使ってよい。 */
    static final String SHARED_MODULE = "core";

    /** ヘキサゴナルの依存の向き（jMolecules の注釈に基づく）。 */
    @ArchTest
    static final ArchRule hexagonal =
            JMoleculesArchitectureRules.ensureHexagonal().allowEmptyShould(true);

    /**
     * domain と application は素の Java にする。SLF4J、JSpecify、jakarta.transaction.Transactional、jMolecules の注釈は使ってよい。
     */
    @ArchTest
    static final ArchRule domainAndApplicationArePlainJava = noClasses()
            .that()
            .resideInAnyPackage("..domain..", "..application..")
            .should()
            .dependOnClassesThat()
            .resideInAnyPackage(
                    "org.springframework..",
                    "jakarta.persistence..",
                    "org.hibernate..",
                    "com.fasterxml.jackson..",
                    "tools.jackson..",
                    "software.amazon..",
                    "java.net.http..")
            .as("domain と application は Spring・JPA・Jackson・HTTP クライアント・AWS SDK に依存しない")
            .allowEmptyShould(true);

    /** 他の機能モジュールの型は、自分の adapter.out.<そのモジュール名> の中だけで使う。 */
    @ArchTest
    static final ArchRule otherModulesOnlyFromOutputAdapter = classes()
            .that()
            .resideInAPackage(BASE_PACKAGE + "..")
            .should(useOtherFeatureModulesOnlyFromOutputAdapter())
            .as("他の機能モジュールの型は adapter.out.<モジュール名> の中だけで使う")
            .allowEmptyShould(true);

    private static ArchCondition<JavaClass> useOtherFeatureModulesOnlyFromOutputAdapter() {
        return new ArchCondition<>("use types of other feature modules only from adapter.out.<module>") {
            @Override
            public void check(JavaClass origin, ConditionEvents events) {
                Optional<String> originModule = featureModuleOf(origin);
                if (originModule.isEmpty()) {
                    return;
                }
                for (Dependency dependency : origin.getDirectDependenciesFromSelf()) {
                    Optional<String> targetModule = featureModuleOf(dependency.getTargetClass());
                    if (targetModule.isEmpty() || targetModule.equals(originModule)) {
                        continue;
                    }
                    String allowedPackage =
                            BASE_PACKAGE + "." + originModule.get() + ".adapter.out." + targetModule.get();
                    String originPackage = origin.getPackageName();
                    if (!originPackage.equals(allowedPackage) && !originPackage.startsWith(allowedPackage + ".")) {
                        events.add(SimpleConditionEvent.violated(
                                dependency,
                                dependency.getDescription() + " — " + targetModule.get() + " の型は " + allowedPackage
                                        + " の中だけで使う"));
                    }
                }
            }
        };
    }

    /** ベースパッケージ直下のパッケージ名をモジュール名とみなす。core と、ベースパッケージ外・直下の型は対象外。 */
    private static Optional<String> featureModuleOf(JavaClass javaClass) {
        String packageName = javaClass.getPackageName();
        String prefix = BASE_PACKAGE + ".";
        if (!packageName.startsWith(prefix)) {
            return Optional.empty();
        }
        String rest = packageName.substring(prefix.length());
        int dot = rest.indexOf('.');
        String module = dot < 0 ? rest : rest.substring(0, dot);
        return module.equals(SHARED_MODULE) ? Optional.empty() : Optional.of(module);
    }
}
