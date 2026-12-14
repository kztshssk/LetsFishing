package com.letsfishing.spots;

import com.letsfishing.core.Coordinates;
import org.jspecify.annotations.Nullable;

/**
 * 登録・編集の入力。入力アダプタで検証を通った値で、ドメインの生成で不変条件を再確認する。
 *
 * @param memo メモ。なければ null
 * @param tideStationCode 潮位観測地点コードの上書き。なければ null（上書きの解除）
 */
public record SpotDraft(
        String name,
        Coordinates location,
        SpotType type,
        int seawardBearingDeg,
        @Nullable String memo,
        boolean comparisonTarget,
        @Nullable String tideStationCode) {}
