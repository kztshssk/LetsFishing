package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import org.junit.jupiter.api.Test;

class SourceAttributionsTest {

    @Test
    void OpenMeteoの出典は表示文とリンクとCCBY40のライセンス() {
        assertThat(SourceAttributions.OPEN_METEO.text()).isEqualTo("Weather data by Open-Meteo.com");
        assertThat(SourceAttributions.OPEN_METEO.link()).isEqualTo(URI.create("https://open-meteo.com/"));
        assertThat(SourceAttributions.OPEN_METEO.license()).isEqualTo("CC BY 4.0");
    }

    @Test
    void 気象庁の出典は表示文と潮位表ページへのリンク() {
        assertThat(SourceAttributions.JMA_TIDE_TABLE.text()).isEqualTo("出典：気象庁ホームページ（潮位表）を加工して作成");
        assertThat(SourceAttributions.JMA_TIDE_TABLE.link())
                .isEqualTo(URI.create("https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php"));
    }

    @Test
    void 使い得るすべての出典はOpenMeteoと気象庁() {
        assertThat(SourceAttributions.ALL)
                .containsExactly(SourceAttributions.OPEN_METEO, SourceAttributions.JMA_TIDE_TABLE);
    }
}
