package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.TidePhase;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class TidePhaseTableTest {

    private static final Path DOCUMENT = Path.of("docs/architecture/conditions-data-format.md");

    private static final String SECTION = "## 潮回り";

    @Test
    void 月齢0から29点9の全区間で文書の表と一致する() throws IOException {
        Map<Integer, TidePhase> documented = documentedTable();

        // 文書の表は月齢（切り捨て）0〜29 をちょうど 1 回ずつ持つ
        assertThat(documented.keySet())
                .containsExactlyInAnyOrderElementsOf(
                        java.util.stream.IntStream.rangeClosed(0, 29).boxed().toList());
        for (int tenths = 0; tenths <= 299; tenths++) {
            double moonAge = tenths / 10.0;
            assertThat(TidePhaseTable.of(moonAge)).as("月齢 %.1f", moonAge).isEqualTo(documented.get((int)
                    Math.floor(moonAge)));
        }
    }

    @ParameterizedTest
    @CsvSource({
        "0.0, OOSHIO",
        "2.99, OOSHIO",
        "3.0, NAKASHIO",
        "6.99, NAKASHIO",
        "7.0, KOSHIO",
        "10.0, NAGASHIO",
        "11.5, WAKASHIO",
        "12.0, NAKASHIO",
        "14.0, OOSHIO",
        "17.99, OOSHIO",
        "18.0, NAKASHIO",
        "22.0, KOSHIO",
        "25.0, NAGASHIO",
        "26.0, WAKASHIO",
        "27.0, NAKASHIO",
        "29.0, OOSHIO",
        "29.99, OOSHIO",
        // 朔望月は最長で約 29.8 日。30 以上が来ても大潮とする（design: 29 以上は大潮）
        "30.2, OOSHIO",
    })
    void 月齢を切り捨てて潮回りを引く(double moonAgeDays, TidePhase expected) {
        assertThat(TidePhaseTable.of(moonAgeDays)).isEqualTo(expected);
    }

    @Test
    void 負の月齢や数でない値は受け付けない() {
        assertThatThrownBy(() -> TidePhaseTable.of(-0.1)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> TidePhaseTable.of(Double.NaN)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> TidePhaseTable.of(Double.POSITIVE_INFINITY))
                .isInstanceOf(IllegalArgumentException.class);
    }

    /** 文書の「潮回り」の節にある表（| 月齢（切り捨て） | 潮回り |）を読む。 */
    private static Map<Integer, TidePhase> documentedTable() throws IOException {
        List<String> lines = Files.readAllLines(DOCUMENT, StandardCharsets.UTF_8);
        int start = lines.indexOf(lines.stream()
                .filter(line -> line.startsWith(SECTION))
                .findFirst()
                .orElseThrow(() -> new AssertionError("文書に潮回りの節がない: " + DOCUMENT)));
        Map<Integer, TidePhase> table = new HashMap<>();
        for (String line : lines.subList(start + 1, lines.size())) {
            if (line.startsWith("## ")) {
                break;
            }
            String[] cells = line.split("\\|");
            // | 0, 1, 2 | 大潮 | → ["", " 0, 1, 2 ", " 大潮 "]
            if (cells.length < 3 || !cells[1].trim().matches("\\d+(, \\d+)*")) {
                continue;
            }
            TidePhase phase = phaseOf(cells[2].trim());
            Arrays.stream(cells[1].split(","))
                    .map(String::trim)
                    .map(Integer::valueOf)
                    .forEach(age -> assertThat(table.put(age, phase))
                            .as("月齢 %d が表に 2 回ある", age)
                            .isNull());
        }
        return table;
    }

    private static TidePhase phaseOf(String label) {
        return Arrays.stream(TidePhase.values())
                .filter(phase -> phase.label().equals(label))
                .findFirst()
                .orElseThrow(() -> new AssertionError("潮回りの表記が TidePhase にない: " + label));
    }
}
