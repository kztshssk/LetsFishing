package com.letsfishing.conditions;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.BusinessException;
import org.junit.jupiter.api.Test;

class InvalidConditionsQueryExceptionTest {

    @Test
    void エラーコードはdesignの表どおりである() {
        assertThat(InvalidConditionsQueryException.OUT_OF_WINDOW).isEqualTo("conditions.out-of-window");
        assertThat(InvalidConditionsQueryException.INVALID_PERIOD).isEqualTo("conditions.invalid-period");
        assertThat(InvalidConditionsQueryException.OUT_OF_AREA).isEqualTo("conditions.out-of-area");
        assertThat(InvalidConditionsQueryException.INVALID_STATION_CODE).isEqualTo("conditions.invalid-station-code");
    }

    @Test
    void 要求の誤りはコードと開発者向けの詳細を持つ業務例外になる() {
        InvalidConditionsQueryException exception = new InvalidConditionsQueryException(
                InvalidConditionsQueryException.INVALID_PERIOD, "startDate is after endDate: 2026-12-17 > 2026-12-16");

        assertThat(exception).isInstanceOf(BusinessException.class);
        assertThat(exception.code()).isEqualTo("conditions.invalid-period");
        assertThat(exception).hasMessage("startDate is after endDate: 2026-12-17 > 2026-12-16");
    }
}
