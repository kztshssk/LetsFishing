package com.letsfishing.core.web;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.UUID;
import org.slf4j.MDC;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 要求 ID を決め、ログの MDC（キー {@code requestId}）と要求の属性（{@code requestId}）に入れる。
 *
 * <p>ALB が付ける {@code X-Amzn-Trace-Id} があればそれを、なければ新しい UUID を使う。構造化ログの全行とエラー画面に同じ ID を出す。
 * エラーの転送（存在しない画面など）でも同じ ID を使い直す。要求が終わったら MDC から消す。{@code CoreConfig} で登録する。
 */
public class RequestIdFilter extends OncePerRequestFilter {

    /** ALB が付ける追跡 ID のヘッダー。 */
    public static final String TRACE_ID_HEADER = "X-Amzn-Trace-Id";

    /** MDC のキーと要求の属性の名前。 */
    public static final String REQUEST_ID = "requestId";

    /** この要求の要求 ID。フィルタを通っていなければ {@code null}。 */
    public static String requestId(HttpServletRequest request) {
        return request.getAttribute(REQUEST_ID) instanceof String id ? id : null;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String requestId = resolve(request);
        request.setAttribute(REQUEST_ID, requestId);
        MDC.put(REQUEST_ID, requestId);
        try {
            chain.doFilter(request, response);
        } finally {
            MDC.remove(REQUEST_ID);
        }
    }

    /** エラーの転送で画面を描く間も、同じ要求 ID をログに出す。 */
    @Override
    protected boolean shouldNotFilterErrorDispatch() {
        return false;
    }

    private static String resolve(HttpServletRequest request) {
        String existing = requestId(request);
        if (existing != null) {
            return existing;
        }
        String traceId = request.getHeader(TRACE_ID_HEADER);
        if (traceId != null && !traceId.isBlank()) {
            return traceId.strip();
        }
        return UUID.randomUUID().toString();
    }
}
