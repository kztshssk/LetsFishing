package com.letsfishing.spots.domain;

import com.letsfishing.spots.SpotConstraints;

/**
 * 釣り場の名前。前後の空白（全角スペース U+3000 を含む {@link Character#isWhitespace} の空白）を除いた値を持つ。
 *
 * <p>常に守るのは「空でない」ことだけ。長さの上限は登録・編集の業務ルールとして {@link #of(String)} で検査する。
 */
public record SpotName(String value) {

    public SpotName {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException("spot name must not be blank");
        }
        if (!value.equals(value.strip())) {
            throw new IllegalArgumentException("spot name must be stripped: '" + value + "'");
        }
    }

    /**
     * 登録・編集の入力から名前を作る。前後の空白を除き、コードポイントで 1〜{@value SpotConstraints#NAME_MAX_LENGTH} 文字かを検査する。
     *
     * @throws IllegalArgumentException 空か、長すぎる
     */
    public static SpotName of(String input) {
        SpotName name = restore(input);
        int length = name.value.codePointCount(0, name.value.length());
        if (length > SpotConstraints.NAME_MAX_LENGTH) {
            throw new IllegalArgumentException(
                    "spot name must be at most " + SpotConstraints.NAME_MAX_LENGTH + " characters: " + length);
        }
        return name;
    }

    /**
     * 保存済みの値から名前を作る。前後の空白を除き、空でないことだけを検査する。
     *
     * @throws IllegalArgumentException 空である
     */
    public static SpotName restore(String stored) {
        if (stored == null) {
            throw new IllegalArgumentException("spot name must not be null");
        }
        return new SpotName(stored.strip());
    }
}
