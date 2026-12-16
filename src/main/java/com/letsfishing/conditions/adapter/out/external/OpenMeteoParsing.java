package com.letsfishing.conditions.adapter.out.external;

import com.letsfishing.conditions.adapter.out.external.ExternalFailures.MalformedResponseException;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.time.format.DateTimeParseException;
import java.util.List;
import org.jspecify.annotations.Nullable;

/** Open-Meteo の要求の座標の書き方と、応答の検証の共通部分。海洋予報のクライアント（4.2）も使う。 */
final class OpenMeteoParsing {

    private OpenMeteoParsing() {}

    /** 座標を指数表記なしの 10 進で書く（{@code 1.0E-4} のような表記を URL に入れない）。 */
    static String plain(double value) {
        return BigDecimal.valueOf(value).stripTrailingZeros().toPlainString();
    }

    /** Open-Meteo の時刻（地方時、秒とオフセットなし）を読む。 */
    static LocalDateTime time(@Nullable String value, int index) {
        if (value == null) {
            throw new MalformedResponseException("hourly.time[" + index + "] is null");
        }
        try {
            return LocalDateTime.parse(value);
        } catch (DateTimeParseException e) {
            throw new MalformedResponseException("hourly.time[" + index + "] is not a local date-time", e);
        }
    }

    static <T> T required(@Nullable T value, String name) {
        if (value == null) {
            throw new MalformedResponseException(name + " is missing");
        }
        return value;
    }

    static <E> List<E> sameLength(@Nullable List<E> values, String name, int size) {
        List<E> list = required(values, "hourly." + name);
        if (list.size() != size) {
            throw new MalformedResponseException(
                    "hourly." + name + " has " + list.size() + " values but hourly.time has " + size);
        }
        return list;
    }
}
