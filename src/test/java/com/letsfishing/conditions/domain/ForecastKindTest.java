package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;

class ForecastKindTest {

    private static final Path MIGRATION = Path.of("src/main/resources/db/migration/V2__create_conditions_cache.sql");

    private static final Pattern KIND_CHECK = Pattern.compile("CHECK \\(kind IN \\(([^)]*)\\)\\)");

    @Test
    void 予報の種類はforecast_cacheのkindのCHECKと一致する() throws IOException {
        String sql = Files.readString(MIGRATION, StandardCharsets.UTF_8);
        Matcher matcher = KIND_CHECK.matcher(sql);
        assertThat(matcher.find()).as("V2 に kind の CHECK がある").isTrue();

        String[] allowed = Arrays.stream(matcher.group(1).split(","))
                .map(String::strip)
                .map(value -> value.substring(1, value.length() - 1))
                .toArray(String[]::new);

        assertThat(Arrays.stream(ForecastKind.values()).map(Enum::name)).containsExactlyInAnyOrder(allowed);
    }

    @Test
    void 予報の種類の名前は列の長さに収まる() {
        // kind は varchar(10)
        assertThat(ForecastKind.values())
                .allSatisfy(kind -> assertThat(kind.name()).hasSizeLessThanOrEqualTo(10));
    }
}
