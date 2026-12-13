package com.letsfishing.spots;

/** 保存先（DB）の障害。業務例外ではない。保存フォームだけが捕まえて再表示する。 */
public final class SpotStorageException extends RuntimeException {

    public SpotStorageException(String message, Throwable cause) {
        super(message, cause);
    }
}
