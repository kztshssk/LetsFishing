package com.letsfishing.spots.domain;

import com.letsfishing.spots.SpotConstraints;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 潮位観測地点コードの上書き。英大文字と数字の 2 文字を常に守る。
 *
 * <p>コードが実在するかは確かめない（要件 2.10）。
 */
public record TideStationCode(String value) {

    private static final Pattern INPUT_PATTERN = Pattern.compile(SpotConstraints.TIDE_STATION_CODE_PATTERN);
    private static final Pattern STORED_PATTERN = Pattern.compile("^[A-Z0-9]{2}$");

    public TideStationCode {
        if (value == null || !STORED_PATTERN.matcher(value).matches()) {
            throw new IllegalArgumentException("tide station code must be 2 uppercase alphanumerics: " + value);
        }
    }

    /**
     * 登録・編集の入力からコードを作る。前後の空白を除き、英数字 2 文字かを検査して英大文字に揃える。
     *
     * @throws IllegalArgumentException 英数字 2 文字でない
     */
    public static TideStationCode of(String input) {
        if (input == null) {
            throw new IllegalArgumentException("tide station code must not be null");
        }
        String stripped = input.strip();
        if (!INPUT_PATTERN.matcher(stripped).matches()) {
            throw new IllegalArgumentException("tide station code must be 2 alphanumerics: " + input);
        }
        return new TideStationCode(stripped.toUpperCase(Locale.ROOT));
    }

    /**
     * 保存済みの値からコードを作る。英大文字と数字の 2 文字であることだけを検査する。
     *
     * @throws IllegalArgumentException 形式が誤っている
     */
    public static TideStationCode restore(String stored) {
        return new TideStationCode(stored);
    }
}
