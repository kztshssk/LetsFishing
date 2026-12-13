plugins {
    java
    id("org.springframework.boot") version "4.1.3"
    id("io.spring.dependency-management") version "1.1.7"
    id("com.diffplug.spotless") version "8.12.0"
}

group = "com.letsfishing"
version = "0.0.1-SNAPSHOT"

java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(25)
    }
}

repositories {
    mavenCentral()
}

// PlantUML はアプリにもテストにも入れず、図の変換だけに使う
val plantuml: Configuration = configurations.create("plantuml")

dependencyManagement {
    imports {
        mavenBom("org.springframework.modulith:spring-modulith-bom:2.1.3")
        mavenBom("org.jmolecules:jmolecules-bom:2025.0.3")
    }
}

dependencies {
    // 画面
    implementation("org.springframework.boot:spring-boot-starter-webmvc")
    implementation("org.springframework.boot:spring-boot-starter-thymeleaf")
    implementation("org.webjars:webjars-locator-lite")
    runtimeOnly("org.webjars.npm:htmx.org:2.0.11")
    runtimeOnly("org.webjars.npm:leaflet:1.9.4")

    // 検証
    implementation("org.springframework.boot:spring-boot-starter-validation")

    // 永続化
    implementation("org.springframework.boot:spring-boot-starter-data-jpa")
    implementation("org.springframework.boot:spring-boot-starter-flyway")
    implementation("org.flywaydb:flyway-database-postgresql")
    runtimeOnly("org.postgresql:postgresql")

    // 運用
    implementation("org.springframework.boot:spring-boot-starter-actuator")
    developmentOnly("org.springframework.boot:spring-boot-docker-compose")

    // モジュールの境界とアーキテクチャの表明
    implementation("org.springframework.modulith:spring-modulith-starter-core")
    implementation("org.jmolecules:jmolecules-hexagonal-architecture")
    implementation("org.jspecify:jspecify")

    // テスト
    testImplementation("org.springframework.boot:spring-boot-starter-test")
    testImplementation("org.springframework.boot:spring-boot-starter-webmvc-test")
    testImplementation("org.springframework.boot:spring-boot-starter-data-jpa-test")
    testImplementation("org.springframework.boot:spring-boot-testcontainers")
    testImplementation("org.springframework.modulith:spring-modulith-starter-test")
    testImplementation("org.testcontainers:testcontainers-junit-jupiter")
    testImplementation("org.testcontainers:testcontainers-postgresql")
    testImplementation("com.tngtech.archunit:archunit-junit5:1.4.2")
    testImplementation("org.jmolecules.integrations:jmolecules-archunit")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")

    // アーキテクチャの図（PlantUML を SVG に変換する。ADR-0018）
    plantuml("net.sourceforge.plantuml:plantuml:1.2026.9")
}

spotless {
    java {
        palantirJavaFormat("2.103.0")
        removeUnusedImports()
        forbidWildcardImports()
        trimTrailingWhitespace()
        endWithNewline()
    }
    kotlinGradle {
        target("*.gradle.kts")
        trimTrailingWhitespace()
        endWithNewline()
    }
}

tasks.withType<Test> {
    useJUnitPlatform()
}

// ---- アーキテクチャの図（ADR-0018）----
// 出力先はソースツリーの中なので、通常の test では生成しない（タグで除外する）
val architectureDocsTag = "architecture-docs"
val architectureDocsDir = layout.projectDirectory.dir("docs/architecture/generated")

tasks.test {
    useJUnitPlatform {
        excludeTags(architectureDocsTag)
    }
}

val generateArchitectureDocs = tasks.register<Test>("generateArchitectureDocs") {
    description = "Spring Modulith の Documenter で、モジュールの図（PlantUML）と Canvas を docs/architecture/generated/ に書き出す。"
    group = "documentation"
    testClassesDirs = sourceSets.test.get().output.classesDirs
    classpath = sourceSets.test.get().runtimeClasspath
    useJUnitPlatform {
        includeTags(architectureDocsTag)
    }
    val outputDir = architectureDocsDir.asFile
    systemProperty("architecture.docs.dir", outputDir.absolutePath)
    // 毎回生成し直す（コードの変化を図に必ず反映する）
    outputs.upToDateWhen { false }
    doLast {
        // OS によらず同じ出力にする（Documenter は OS の改行コードで書き、末尾に改行を付けない）
        outputDir.walkTopDown().filter { it.isFile }.forEach { file ->
            val text = file.readText()
            val normalized = text.replace("\r\n", "\n").let { if (it.endsWith("\n")) it else it + "\n" }
            if (normalized != text) {
                file.writeText(normalized)
            }
        }
    }
}

tasks.register<JavaExec>("architectureDocs") {
    description = "モジュールの図を生成し、PlantUML で SVG に変換する（外部の描画サーバーは使わない）。"
    group = "documentation"
    dependsOn(generateArchitectureDocs)
    classpath = plantuml
    mainClass = "net.sourceforge.plantuml.Run"
    javaLauncher = javaToolchains.launcherFor(java.toolchain)
    // SANDBOX: ファイルや URL の読み込みを禁じ、同梱の標準ライブラリ（C4 を含む）だけを使う
    systemProperty("PLANTUML_SECURITY_PROFILE", "SANDBOX")
    systemProperty("java.awt.headless", "true")
    val outputDir = architectureDocsDir.asFile
    argumentProviders.add(
        CommandLineArgumentProvider {
            // smetana: Graphviz を使わない配置エンジン。Graphviz の有無や版で図が変わらないようにする
            listOf(
                "--svg",
                "--charset",
                "UTF-8",
                "--pragma",
                "layout=smetana",
                "--disable-metadata",
                "--stop-on-error",
                "--no-error-image",
            ) +
                outputDir.listFiles { file -> file.name.endsWith(".puml") }!!.sorted().map { it.absolutePath }
        },
    )
}
