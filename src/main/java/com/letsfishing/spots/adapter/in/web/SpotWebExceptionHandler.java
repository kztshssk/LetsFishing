package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.SpotNotFoundException;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Map;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.HandlerMapping;
import org.springframework.web.servlet.ModelAndView;

/**
 * spots の画面で、対象の釣り場がないことを 404 にするハンドラ（要件 4.5、5.4、steering の error-handling.md「業務ルールの違反」）。
 *
 * <p>{@link SpotNotFoundException} と、パスの {@code {id}} が UUID として読めないこと（{@link MethodArgumentTypeMismatchException}）を扱う。
 * htmx の要求には比較対象の欄と同じ形の「見つかりません」の部分 HTML を、それ以外には共通レイアウトの中の {@code spots/not-found} を返す。
 * 業務例外なのでログは DEBUG だけにする。
 *
 * <p>core の {@code GlobalExceptionHandler}（最も低い優先度）より先に働くよう、最も高い優先度にする。対象のコントローラーは
 * {@code assignableTypes} に並べる。
 */
@ControllerAdvice(assignableTypes = {SpotFormController.class, SpotListController.class})
@Order(Ordered.HIGHEST_PRECEDENCE)
class SpotWebExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(SpotWebExceptionHandler.class);

    static final String HTMX_REQUEST_HEADER = "HX-Request";

    static final String NOT_FOUND_PAGE_VIEW = "spots/not-found";

    @ExceptionHandler(SpotNotFoundException.class)
    ModelAndView handleNotFound(SpotNotFoundException exception, HttpServletRequest request) {
        log.debug(
                "Spot not found while handling {} {}: {}",
                request.getMethod(),
                request.getRequestURI(),
                exception.getMessage());
        return notFound(request);
    }

    /**
     * パスの変数が読めないときだけ 404 にする。要求のパラメータ（比較対象の真偽値など）の型の不一致は入力の誤りなので、投げ直して既定の 400 に任せる。
     */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    ModelAndView handleTypeMismatch(MethodArgumentTypeMismatchException exception, HttpServletRequest request)
            throws MethodArgumentTypeMismatchException {
        if (!exception.getParameter().hasParameterAnnotation(PathVariable.class)) {
            throw exception;
        }
        log.debug(
                "Path variable '{}' is not readable while handling {} {}",
                exception.getName(),
                request.getMethod(),
                request.getRequestURI());
        return notFound(request);
    }

    private static ModelAndView notFound(HttpServletRequest request) {
        if ("true".equalsIgnoreCase(request.getHeader(HTMX_REQUEST_HEADER))) {
            ModelAndView fragment = new ModelAndView(SpotListController.TOGGLE_VIEW, HttpStatus.NOT_FOUND);
            // 差し替えた後も同じ欄の id を保つ。値は Thymeleaf が属性に入れるときにエスケープする
            fragment.addObject("spotId", pathVariable(request, "id"));
            return fragment;
        }
        return new ModelAndView(NOT_FOUND_PAGE_VIEW, HttpStatus.NOT_FOUND);
    }

    private static @Nullable String pathVariable(HttpServletRequest request, String name) {
        if (request.getAttribute(HandlerMapping.URI_TEMPLATE_VARIABLES_ATTRIBUTE) instanceof Map<?, ?> variables
                && variables.get(name) instanceof String value) {
            return value;
        }
        return null;
    }
}
