package com.letsfishing.core;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class BusinessExceptionTest {

    private static final class SampleException extends BusinessException {
        SampleException(String detail) {
            super("sample.something-wrong", detail);
        }
    }

    @Test
    void エラーコードと開発者向けの詳細を持つ非検査例外になる() {
        BusinessException exception = new SampleException("detail for logs");

        assertThat(exception.code()).isEqualTo("sample.something-wrong");
        assertThat(exception).hasMessage("detail for logs").isInstanceOf(RuntimeException.class);
    }
}
