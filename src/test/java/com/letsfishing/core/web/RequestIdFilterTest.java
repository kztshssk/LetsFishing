package com.letsfishing.core.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

/** 要求 ID のフィルタの単体テスト（steering の error-handling.md「ログ」）。 */
class RequestIdFilterTest {

    private final RequestIdFilter filter = new RequestIdFilter();

    @AfterEach
    void clearMdc() {
        MDC.clear();
    }

    @Test
    void ALBの追跡IDがあればそれを要求IDとしてMDCと要求の属性に入れる() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/spots");
        request.addHeader("X-Amzn-Trace-Id", "Root=1-67891233-abcdef012345678912345678");
        AtomicReference<String> mdcInChain = new AtomicReference<>();

        filter.doFilter(request, new MockHttpServletResponse(), (req, res) -> mdcInChain.set(MDC.get("requestId")));

        assertThat(mdcInChain.get()).isEqualTo("Root=1-67891233-abcdef012345678912345678");
        assertThat(request.getAttribute("requestId")).isEqualTo("Root=1-67891233-abcdef012345678912345678");
        assertThat(RequestIdFilter.requestId(request)).isEqualTo("Root=1-67891233-abcdef012345678912345678");
    }

    @Test
    void 追跡IDがなければ新しいUUIDを要求IDにする() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/spots");
        AtomicReference<String> mdcInChain = new AtomicReference<>();

        filter.doFilter(request, new MockHttpServletResponse(), (req, res) -> mdcInChain.set(MDC.get("requestId")));

        assertThat(mdcInChain.get()).isNotBlank();
        assertThat(UUID.fromString(mdcInChain.get())).isNotNull();
        assertThat(request.getAttribute("requestId")).isEqualTo(mdcInChain.get());
    }

    @Test
    void 要求が終わるとMDCから要求IDを消す() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/spots");

        filter.doFilter(request, new MockHttpServletResponse(), (req, res) -> {});

        assertThat(MDC.get("requestId")).isNull();
    }

    @Test
    void 後続が例外を投げてもMDCから要求IDを消す() {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/spots");

        assertThatThrownBy(() -> filter.doFilter(request, new MockHttpServletResponse(), (req, res) -> {
                    throw new IllegalStateException("boom");
                }))
                .isInstanceOf(IllegalStateException.class);

        assertThat(MDC.get("requestId")).isNull();
    }
}
