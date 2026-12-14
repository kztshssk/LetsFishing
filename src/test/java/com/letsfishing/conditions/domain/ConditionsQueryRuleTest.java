package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.InvalidConditionsQueryException;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class ConditionsQueryRuleTest {

    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final Coordinates TOKYO = new Coordinates(35.6812, 139.7671);

    private static ConditionsQuery query(LocalDate start, LocalDate end) {
        return new ConditionsQuery(TOKYO, start, end, null);
    }

    private static void assertRejected(ConditionsQuery query, String code) {
        assertThatThrownBy(() -> ConditionsQueryRule.validate(query, TODAY))
                .isInstanceOfSatisfying(
                        InvalidConditionsQueryException.class,
                        e -> assertThat(e.code()).isEqualTo(code));
    }

    private static void assertAccepted(ConditionsQuery query) {
        assertThatCode(() -> ConditionsQueryRule.validate(query, TODAY)).doesNotThrowAnyException();
    }

    @Test
    void 今日から三日後までの期間を受け付ける() {
        assertAccepted(query(TODAY, TODAY.plusDays(3)));
        assertAccepted(query(TODAY, TODAY));
        assertAccepted(query(TODAY.plusDays(3), TODAY.plusDays(3)));
    }

    @Test
    void 昨日を含む期間を範囲外として拒否する() {
        assertRejected(query(TODAY.minusDays(1), TODAY), InvalidConditionsQueryException.OUT_OF_WINDOW);
    }

    @Test
    void 四日後を含む期間を範囲外として拒否する() {
        assertRejected(query(TODAY, TODAY.plusDays(4)), InvalidConditionsQueryException.OUT_OF_WINDOW);
    }

    @Test
    void 開始日が終了日より後なら期間の指定の誤りとして拒否する() {
        assertRejected(query(TODAY.plusDays(1), TODAY), InvalidConditionsQueryException.INVALID_PERIOD);
    }

    @Test
    void 期間の順序を期間の範囲より先に検査する() {
        assertRejected(query(TODAY.plusDays(5), TODAY.minusDays(1)), InvalidConditionsQueryException.INVALID_PERIOD);
    }

    @ParameterizedTest
    @CsvSource({"20, 122", "46, 154", "20, 154", "46, 122"})
    void 日本周辺の範囲の両端の座標を受け付ける(double latitude, double longitude) {
        assertAccepted(new ConditionsQuery(new Coordinates(latitude, longitude), TODAY, TODAY, null));
    }

    @ParameterizedTest
    @CsvSource({"19.9999, 139", "46.0001, 139", "35, 121.9999", "35, 154.0001"})
    void 日本周辺の範囲の外の座標を拒否する(double latitude, double longitude) {
        assertRejected(
                new ConditionsQuery(new Coordinates(latitude, longitude), TODAY, TODAY, null),
                InvalidConditionsQueryException.OUT_OF_AREA);
    }

    @Test
    void 期間の範囲を座標より先に検査する() {
        assertRejected(
                new ConditionsQuery(new Coordinates(0, 0), TODAY, TODAY.plusDays(4), "ab"),
                InvalidConditionsQueryException.OUT_OF_WINDOW);
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"AB", "A1", "12"})
    void 英大文字と数字二文字の地点コードと指定なしを受け付ける(@Nullable String code) {
        assertAccepted(new ConditionsQuery(TOKYO, TODAY, TODAY, code));
    }

    @ParameterizedTest
    @ValueSource(strings = {"ab", "A", "ABC", "", "A-", " AB"})
    void 形式に合わない地点コードを拒否する(String code) {
        assertRejected(
                new ConditionsQuery(TOKYO, TODAY, TODAY, code), InvalidConditionsQueryException.INVALID_STATION_CODE);
    }

    @Test
    void 座標を地点コードより先に検査する() {
        assertRejected(
                new ConditionsQuery(new Coordinates(0, 0), TODAY, TODAY, "ab"),
                InvalidConditionsQueryException.OUT_OF_AREA);
    }
}
