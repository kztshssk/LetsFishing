package com.letsfishing.conditions;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.Coordinates;
import com.tngtech.archunit.core.domain.JavaClass;
import com.tngtech.archunit.core.domain.JavaModifier;
import com.tngtech.archunit.core.importer.ClassFileImporter;
import com.tngtech.archunit.core.importer.ImportOption;
import java.io.IOException;
import java.lang.reflect.RecordComponent;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * 条件データの形式の文書（{@code docs/architecture/conditions-data-format.md}）が、公開 API の record の項目名と列挙の値をすべて載せていることを確かめる（要件
 * 10.1）。
 *
 * <p>公開 API の型は、このパッケージ直下の public な record と enum をクラスファイルから集める。型や項目を足したのに文書を直し忘れると失敗する。
 */
class ConditionsDataFormatDocumentTest {

    private static final Path DOCUMENT = Path.of("docs/architecture/conditions-data-format.md");

    private static String document;

    private static List<Class<?>> publicTypes;

    @BeforeAll
    static void load() throws IOException {
        document = Files.readString(DOCUMENT, StandardCharsets.UTF_8);
        publicTypes = new ClassFileImporter()
                        .withImportOption(ImportOption.Predefined.DO_NOT_INCLUDE_TESTS)
                        .importPackages(ConditionsDataFormatDocumentTest.class.getPackageName())
                        .stream()
                        .filter(c -> c.getPackageName().equals(ConditionsDataFormatDocumentTest.class.getPackageName()))
                        .filter(c -> c.getModifiers().contains(JavaModifier.PUBLIC) && c.isTopLevelClass())
                        .filter(c -> c.isRecord() || c.isEnum())
                        .map(JavaClass::reflect)
                        .toList();
    }

    @Test
    void 公開APIのrecordと列挙をクラスファイルから集められる() {
        assertThat(publicTypes)
                .contains(
                        MarineConditions.class,
                        HourlyConditions.class,
                        DailyConditions.class,
                        SourceStatus.class,
                        SourceProblem.class,
                        TideSource.class,
                        TideDatum.class,
                        StationSelection.class);
    }

    @Test
    void 公開APIの型の名前がすべて文書に現れる() {
        for (Class<?> type : publicTypes) {
            assertThat(document).as("型 %s", type.getSimpleName()).contains("`" + type.getSimpleName() + "`");
        }
    }

    @Test
    void recordの項目名がすべて文書に現れる() {
        for (Class<?> type : publicTypes) {
            if (!type.isRecord()) {
                continue;
            }
            for (RecordComponent component : type.getRecordComponents()) {
                assertThat(document)
                        .as("%s.%s", type.getSimpleName(), component.getName())
                        .contains("`" + component.getName() + "`");
            }
        }
    }

    @Test
    void 列挙の値がすべて文書に現れる() {
        for (Class<?> type : publicTypes) {
            if (!type.isEnum()) {
                continue;
            }
            for (Object constant : type.getEnumConstants()) {
                String name = ((Enum<?>) constant).name();
                assertThat(document).as("%s.%s", type.getSimpleName(), name).contains("`" + name + "`");
            }
        }
    }

    @Test
    void 結果の形式の版が文書に現れる() {
        assertThat(document).contains("`schemaVersion`").contains("`\"" + MarineConditions.SCHEMA_VERSION + "\"`");
    }

    @Test
    void coreの座標の項目名が文書に現れる() {
        Arrays.stream(Coordinates.class.getRecordComponents())
                .forEach(component -> assertThat(document)
                        .as("Coordinates.%s", component.getName())
                        .contains("`" + component.getName() + "`"));
    }
}
