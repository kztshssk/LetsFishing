package com.letsfishing.conditions;

import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 条件データの要求。値の検証は本機能が行い、誤りは {@link InvalidConditionsQueryException} にする。
 *
 * @param location 緯度・経度（度）
 * @param startDate 開始日（Asia/Tokyo の暦日）
 * @param endDate 終了日（Asia/Tokyo の暦日）
 * @param tideStationCode 潮位観測地点コード（英大文字・数字 2 文字）。指定がなければ null
 */
@NamedInterface("query")
public record ConditionsQuery(
        Coordinates location,
        LocalDate startDate,
        LocalDate endDate,
        @Nullable String tideStationCode) {}
