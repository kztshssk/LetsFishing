package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class ForecastWindowTest {

    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final Coordinates MERA = new Coordinates(34.9249, 139.8351);

    @Test
    void 今日から3日後までの4日分を取得の窓にする() {
        ForecastWindow window = ForecastWindow.startingOn(MERA, TODAY);

        assertThat(window.location()).isEqualTo(MERA);
        assertThat(window.startDate()).isEqualTo(TODAY);
        assertThat(window.endDate()).isEqualTo(LocalDate.of(2026, 12, 18));
        assertThat(window.endDate()).isEqualTo(TODAY.plusDays(ConditionsQueryRule.MAX_DAYS_AHEAD));
    }

    @Test
    void 年をまたぐ窓の終わりの日() {
        ForecastWindow window = ForecastWindow.startingOn(MERA, LocalDate.of(2026, 12, 30));

        assertThat(window.endDate()).isEqualTo(LocalDate.of(2027, 1, 2));
    }

    @Test
    void 保存のキーは窓の座標を丸めた値() {
        ForecastWindow window = ForecastWindow.startingOn(MERA, TODAY);

        assertThat(window.key()).isEqualTo(ForecastKey.of(new Coordinates(34.92, 139.84)));
    }

    @ParameterizedTest
    @CsvSource({
        // 窓は 2026-12-15〜2026-12-18
        "2026-12-15, 2026-12-18, true",
        "2026-12-15, 2026-12-15, true",
        "2026-12-18, 2026-12-18, true",
        "2026-12-16, 2026-12-17, true",
        "2026-12-14, 2026-12-15, false",
        "2026-12-14, 2026-12-18, false",
        "2026-12-15, 2026-12-19, false",
        "2026-12-19, 2026-12-19, false",
        "2026-12-13, 2026-12-14, false"
    })
    void 要求の期間をすべて含むときだけ含むと判定する(LocalDate from, LocalDate to, boolean expected) {
        ForecastWindow window = ForecastWindow.startingOn(MERA, TODAY);

        assertThat(window.covers(from, to)).isEqualTo(expected);
    }

    @Test
    void 前日に保存した窓は今日から2日後までを含み3日後を含まない() {
        // 日付が変わると、保存した窓は要求の期間をまかなえなくなる（design「予報の取得の方針」）
        ForecastWindow yesterdays = ForecastWindow.startingOn(MERA, TODAY.minusDays(1));

        assertThat(yesterdays.covers(TODAY, TODAY.plusDays(2))).isTrue();
        assertThat(yesterdays.covers(TODAY, TODAY.plusDays(3))).isFalse();
    }

    @Test
    void 開始日が終了日より後の期間は判定しない() {
        ForecastWindow window = ForecastWindow.startingOn(MERA, TODAY);

        assertThatThrownBy(() -> window.covers(TODAY.plusDays(1), TODAY)).isInstanceOf(IllegalArgumentException.class);
    }
}
