package com.letsfishing.spots;

import com.letsfishing.core.Coordinates;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 釣り場の読み取り結果。不変の値で、受け取った側が変えても保存済みの釣り場には影響しない。
 *
 * @param id 識別子
 * @param name 名前（前後の空白を除いたもの）
 * @param location 緯度・経度（度）
 * @param type 種別
 * @param seawardBearingDeg 海側の方位（0〜359）。岸から海へ向かう方向で、北 0°・時計回り
 * @param memo メモ。未入力なら null
 * @param comparisonTarget 比較対象かどうか
 * @param tideStationCode 潮位観測地点コードの上書き（英大文字 2 文字）。上書きがなければ null
 */
@NamedInterface("query")
public record SpotView(
        SpotId id,
        String name,
        Coordinates location,
        SpotType type,
        int seawardBearingDeg,
        @Nullable String memo,
        boolean comparisonTarget,
        @Nullable String tideStationCode) {}
