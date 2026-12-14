package com.letsfishing;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Path;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.springframework.modulith.core.ApplicationModules;
import org.springframework.modulith.docs.Documenter;
import org.springframework.modulith.docs.Documenter.CanvasOptions;
import org.springframework.modulith.docs.Documenter.DiagramOptions;
import org.springframework.modulith.docs.Documenter.Options;

/**
 * モジュール構成の図と Application Module Canvas を、コードから生成する（ADR-0018）。
 *
 * <p>ソースツリー（{@code docs/architecture/generated/}）を書き換えるため、通常の {@code ./gradlew test} ではタグで除外し、
 * {@code ./gradlew architectureDocs} だけで実行する。出力先はタスクがシステムプロパティ {@value #OUTPUT_DIR_PROPERTY} で渡す。
 */
@Tag("architecture-docs")
class ArchitectureDocumentationTest {

    static final String OUTPUT_DIR_PROPERTY = "architecture.docs.dir";

    @Test
    void モジュール間の依存の図とCanvasを書き出す() {
        String outputDir = System.getProperty(OUTPUT_DIR_PROPERTY);
        assertThat(outputDir)
                .as("出力先のシステムプロパティ %s（./gradlew architectureDocs で実行する）", OUTPUT_DIR_PROPERTY)
                .isNotBlank();

        ApplicationModules modules = ApplicationModules.of(LetsFishingApplication.class);
        DiagramOptions diagramOptions = DiagramOptions.defaults();

        new Documenter(modules, Options.defaults().withOutputFolder(outputDir))
                .writeModulesAsPlantUml(diagramOptions)
                .writeIndividualModulesAsPlantUml(diagramOptions)
                .writeModuleCanvases(CanvasOptions.defaults())
                .writeAggregatingDocument(diagramOptions, CanvasOptions.defaults());

        Path dir = Path.of(outputDir);
        assertThat(dir.resolve("components.puml")).exists();
        modules.forEach(module -> {
            String id = module.getIdentifier().toString();
            assertThat(dir.resolve("module-" + id + ".puml")).exists();
            assertThat(dir.resolve("module-" + id + ".adoc")).exists();
        });
        assertThat(dir.resolve("all-docs.adoc")).exists();
    }
}
