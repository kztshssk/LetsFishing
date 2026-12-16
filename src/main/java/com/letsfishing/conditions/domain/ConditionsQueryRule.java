package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.InvalidConditionsQueryException;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import java.util.regex.Pattern;

/**
 * 条件データの要求の検証。違反は {@link InvalidConditionsQueryException} にする。
 *
 * <p>検査の順序は、期間の順序（要件 1.4）→ 期間の範囲（要件 1.3）→ 座標（要件 1.5）→ 地点コード（要件 1.6）で、最初の違反で例外にする。
 */
public final class ConditionsQueryRule {

    /** 今日から何日後までの日を受け付けるか。 */
    static final int MAX_DAYS_AHEAD = 3;

    // 日本周辺の範囲（両端を含む）。spots に依存しないため、spots の SpotConstraints と同じ値を本モジュールで持つ
    static final double LATITUDE_MIN = 20;
    static final double LATITUDE_MAX = 46;
    static final double LONGITUDE_MIN = 122;
    static final double LONGITUDE_MAX = 154;

    private static final Pattern STATION_CODE_PATTERN = Pattern.compile("^[A-Z0-9]{2}$");

    private ConditionsQueryRule() {}

    /**
     * 要求を検証する。
     *
     * @param query 条件データの要求
     * @param today 今日（Asia/Tokyo の暦日）。ユースケースが {@code Clock} から求めて渡す
     * @throws InvalidConditionsQueryException 要求が不正
     */
    public static void validate(ConditionsQuery query, LocalDate today) {
        LocalDate start = query.startDate();
        LocalDate end = query.endDate();
        if (start.isAfter(end)) {
            throw new InvalidConditionsQueryException(
                    InvalidConditionsQueryException.INVALID_PERIOD,
                    "start date must not be after end date: " + start + " > " + end);
        }
        LocalDate lastDay = today.plusDays(MAX_DAYS_AHEAD);
        if (start.isBefore(today) || end.isAfter(lastDay)) {
            throw new InvalidConditionsQueryException(
                    InvalidConditionsQueryException.OUT_OF_WINDOW,
                    "period must be within " + today + " to " + lastDay + ": " + start + " to " + end);
        }
        Coordinates location = query.location();
        if (!isInArea(location)) {
            throw new InvalidConditionsQueryException(
                    InvalidConditionsQueryException.OUT_OF_AREA,
                    "coordinates must be within latitude 20 to 46 and longitude 122 to 154: "
                            + location.latitude()
                            + ", "
                            + location.longitude());
        }
        String stationCode = query.tideStationCode();
        if (stationCode != null && !STATION_CODE_PATTERN.matcher(stationCode).matches()) {
            throw new InvalidConditionsQueryException(
                    InvalidConditionsQueryException.INVALID_STATION_CODE,
                    "tide station code must be 2 uppercase alphanumerics: " + stationCode);
        }
    }

    private static boolean isInArea(Coordinates location) {
        double latitude = location.latitude();
        double longitude = location.longitude();
        return latitude >= LATITUDE_MIN
                && latitude <= LATITUDE_MAX
                && longitude >= LONGITUDE_MIN
                && longitude <= LONGITUDE_MAX;
    }
}
