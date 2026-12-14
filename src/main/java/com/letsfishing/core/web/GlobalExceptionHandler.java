package com.letsfishing.core.web;

import jakarta.servlet.http.HttpServletRequest;
import org.apache.tomcat.util.http.InvalidParameterException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.TypeMismatchException;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.web.ErrorResponse;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.servlet.ModelAndView;

/**
 * 想定外の例外を 500 にする共通のハンドラ（steering の error-handling.md「想定外の失敗」）。
 *
 * <p>最も低い優先度で働き、各モジュールの業務例外のハンドラが扱わなかった例外だけを受ける。ERROR のログをスタックトレース付きで1回だけ出し、
 * 画面には一般的なメッセージと要求 ID だけを出す。htmx の要求には差し替え先に入るエラーの部分 HTML を、それ以外には共通レイアウトの 5xx の画面を返す。
 *
 * <p>Spring MVC の 4xx の例外（{@link ErrorResponse} を実装するもの。存在しない画面、許されないメソッドなど）は扱わず、そのまま投げ直して既定の処理に任せる。
 *
 * <p>{@link ErrorResponse} を実装しない要求の誤り（値の型が合わない {@link TypeMismatchException}、UTF-8 として読めない値で Tomcat が投げる
 * {@link InvalidParameterException}）は、利用者の入力の誤りとして 400 にする。ERROR のログは出さない。
 */
@ControllerAdvice
@Order(Ordered.LOWEST_PRECEDENCE)
class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    static final String HTMX_REQUEST_HEADER = "HX-Request";

    static final String PAGE_VIEW = "error/5xx";

    static final String FRAGMENT_VIEW = "fragments/error-panel";

    static final String BAD_REQUEST_VIEW = "error/4xx";

    @ExceptionHandler(Exception.class)
    ModelAndView handleUnexpected(Exception exception, HttpServletRequest request) throws Exception {
        if (exception instanceof ErrorResponse) {
            throw exception;
        }
        if (exception instanceof TypeMismatchException || exception instanceof InvalidParameterException) {
            log.debug("Bad request {} {}: {}", request.getMethod(), request.getRequestURI(), exception.toString());
            return new ModelAndView(BAD_REQUEST_VIEW, HttpStatus.BAD_REQUEST);
        }
        log.error("Unexpected error while handling {} {}", request.getMethod(), request.getRequestURI(), exception);

        String view = "true".equalsIgnoreCase(request.getHeader(HTMX_REQUEST_HEADER)) ? FRAGMENT_VIEW : PAGE_VIEW;
        ModelAndView modelAndView = new ModelAndView(view, HttpStatus.INTERNAL_SERVER_ERROR);
        modelAndView.addObject(RequestIdFilter.REQUEST_ID, RequestIdFilter.requestId(request));
        return modelAndView;
    }
}
