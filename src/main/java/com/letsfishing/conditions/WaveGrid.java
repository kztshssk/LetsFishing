package com.letsfishing.conditions;

import com.letsfishing.core.Coordinates;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 波の値の格子点。
 *
 * @param gridPoint 海洋予報が実際に値を返した格子点。なければ null
 * @param distanceKm 指定座標から格子点までの大圏距離（km）。格子点がなければ null
 * @param farFromLocation 距離が警告距離以上なら true（波の値は沖合の状況を表す）
 */
@NamedInterface("query")
public record WaveGrid(
        @Nullable Coordinates gridPoint, @Nullable Double distanceKm, boolean farFromLocation) {}
