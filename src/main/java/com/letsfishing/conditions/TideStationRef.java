package com.letsfishing.conditions;

import com.letsfishing.core.Coordinates;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 潮位観測地点。
 *
 * @param code 地点記号
 * @param name 地点名。観測地点マスタにない指定コードなら null
 * @param location 緯度・経度（度）。観測地点マスタにない指定コードなら null
 * @param distanceKm 指定座標から観測地点までの大圏距離（km）。座標がなければ null
 */
@NamedInterface("query")
public record TideStationRef(
        String code,
        @Nullable String name,
        @Nullable Coordinates location,
        @Nullable Double distanceKm) {}
