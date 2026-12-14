package com.letsfishing.conditions.adapter.out.external;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 外部ソースの実データの見本（{@code src/test/resources/conditions/}）が、ネットワークに出ずにクラスパスから読め、
 * research.md に記録した形をしていることを確かめる（要件 10.4）。解析そのものは解析器とクライアントのテストで扱う。
 */
class ConditionsFixturesTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    private static final List<String> WEATHER_VARIABLES =
            List.of("wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "precipitation", "weather_code");

    private static final List<String> MARINE_VARIABLES = List.of(
            "wave_height",
            "wave_direction",
            "wave_period",
            "swell_wave_height",
            "swell_wave_direction",
            "swell_wave_period",
            "sea_level_height_msl");

    @Test
    void 気象予報の見本は4日分の時刻と変数ごとの配列を持つ() throws IOException {
        JsonNode root = JSON.readTree(read("conditions/open-meteo-forecast.json"));

        assertThat(root.get("timezone").asString()).isEqualTo("Asia/Tokyo");
        assertHourlyArrays(root, WEATHER_VARIABLES);
        assertThat(root.get("hourly_units").get("wind_speed_10m").asString()).isEqualTo("m/s");
    }

    @Test
    void 海洋予報の見本は格子点の座標と変数ごとの配列を持つ() throws IOException {
        JsonNode root = JSON.readTree(read("conditions/open-meteo-marine.json"));

        assertThat(root.get("latitude").isNumber()).isTrue();
        assertThat(root.get("longitude").isNumber()).isTrue();
        assertThat(root.get("timezone").asString()).isEqualTo("Asia/Tokyo");
        assertHourlyArrays(root, MARINE_VARIABLES);
    }

    @Test
    void 潮位表の見本はASCIIの136文字の行で空き枠を含む() throws IOException {
        byte[] bytes = read("conditions/jma-tide-MR-2026.txt");
        for (byte b : bytes) {
            assertThat(b).isBetween((byte) 0x00, (byte) 0x7f);
        }
        List<String> lines =
                new String(bytes, StandardCharsets.US_ASCII).lines().toList();

        assertThat(lines).hasSizeGreaterThanOrEqualTo(3);
        assertThat(lines).allSatisfy(line -> {
            assertThat(line).hasSize(136);
            assertThat(line.substring(78, 80)).isEqualTo("MR");
        });
        assertThat(lines).anySatisfy(line -> assertThat(line.substring(80)).contains("9999999"));
    }

    private static void assertHourlyArrays(JsonNode root, List<String> variables) {
        JsonNode hourly = root.get("hourly");
        JsonNode time = hourly.get("time");
        assertThat(time.isArray()).isTrue();
        assertThat(time.size()).isEqualTo(4 * 24);
        assertThat(time.get(0).asString()).matches("\\d{4}-\\d{2}-\\d{2}T00:00");
        for (String variable : variables) {
            JsonNode values = hourly.get(variable);
            assertThat(values).as(variable).isNotNull();
            assertThat(values.isArray()).as(variable).isTrue();
            assertThat(values.size()).as(variable).isEqualTo(time.size());
        }
    }

    private static byte[] read(String path) throws IOException {
        try (InputStream in = ConditionsFixturesTest.class.getClassLoader().getResourceAsStream(path)) {
            assertThat(in).as(path).isNotNull();
            return in.readAllBytes();
        }
    }
}
