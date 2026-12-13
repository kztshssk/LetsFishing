package com.letsfishing.core;

/**
 * 業務ルールの違反を表す例外の基底。各モジュールの公開 API の業務例外はこれを継承する。
 *
 * <p>{@code @Transactional} の既定でロールバックさせるため非検査例外にする。エラーコードは {@code <モジュール>.<内容>} の形の安定した文字列とし、
 * メッセージは開発者向け（英語、ログ用）で画面には出さない。
 */
public abstract class BusinessException extends RuntimeException {

    private final String code;

    protected BusinessException(String code, String detail) {
        super(detail);
        this.code = code;
    }

    public String code() {
        return code;
    }
}
