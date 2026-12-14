package com.letsfishing.conditions;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import org.junit.jupiter.api.Test;

class ConditionsEnumsTest {

    @Test
    void 潮回りは大潮から若潮までの5つで日本語の表記を持つ() {
        assertThat(TidePhase.values())
                .extracting(TidePhase::name, TidePhase::label)
                .containsExactly(
                        tuple("OOSHIO", "大潮"),
                        tuple("NAKASHIO", "中潮"),
                        tuple("KOSHIO", "小潮"),
                        tuple("NAGASHIO", "長潮"),
                        tuple("WAKASHIO", "若潮"));
    }

    @Test
    void 取得状態は正常と欠損と代替の3つ() {
        assertThat(SourceState.values()).extracting(SourceState::name).containsExactly("OK", "MISSING", "FALLBACK");
    }

    @Test
    void 欠損と代替の理由は外部の障害と控えた場合と潮位表を使えない理由からなる() {
        assertThat(SourceProblem.values())
                .extracting(SourceProblem::name)
                .containsExactly(
                        "TIMEOUT",
                        "RATE_LIMITED",
                        "UPSTREAM_ERROR",
                        "MALFORMED_RESPONSE",
                        "BACKING_OFF",
                        "NO_STATION_NEARBY",
                        "NOT_PUBLISHED",
                        "INCOMPLETE_TABLE");
    }

    @Test
    void 潮位のソースは気象庁の潮位表とOpen_Meteoの海面高度となしの3つ() {
        assertThat(TideSource.values())
                .extracting(TideSource::name)
                .containsExactly("JMA_TIDE_TABLE", "OPEN_METEO_SEA_LEVEL", "NONE");
    }

    @Test
    void 潮位の基準面は潮位表の基準面と平均海面の2つ() {
        assertThat(TideDatum.values())
                .extracting(TideDatum::name)
                .containsExactly("TIDE_TABLE_DATUM", "MEAN_SEA_LEVEL");
    }

    @Test
    void 観測地点の選ばれ方は指定と最寄りとなしの3つ() {
        assertThat(StationSelection.values())
                .extracting(StationSelection::name)
                .containsExactly("SPECIFIED", "NEAREST", "NONE");
    }
}
