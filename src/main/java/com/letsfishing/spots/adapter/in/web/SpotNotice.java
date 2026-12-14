package com.letsfishing.spots.adapter.in.web;

import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * 一覧画面に出す告知の種類。一覧の URL の {@code notice} で受け取る（{@code /spots?notice=deleted}）。
 *
 * <p>状態を HTTP セッションに持たないために URL で渡す。文言はメッセージファイルから引き、受け取った値を画面にそのまま出すことはない。
 */
enum SpotNotice {
    DELETED("deleted", "spots.notice.deleted"),
    NOT_FOUND("not-found", "spots.notice.not-found");

    private final String value;
    private final String messageKey;

    SpotNotice(String value, String messageKey) {
        this.value = value;
        this.messageKey = messageKey;
    }

    /** URL に付ける値。 */
    String value() {
        return value;
    }

    /** 文言のキー。 */
    String messageKey() {
        return messageKey;
    }

    /** URL の値から告知の種類を読み取る。値がないか知らない値なら空を返す。 */
    static Optional<SpotNotice> fromValue(@Nullable String value) {
        for (SpotNotice notice : values()) {
            if (notice.value.equals(value)) {
                return Optional.of(notice);
            }
        }
        return Optional.empty();
    }
}
