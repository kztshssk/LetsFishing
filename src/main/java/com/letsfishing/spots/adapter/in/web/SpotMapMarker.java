package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.SpotView;

/**
 * 一覧の地図に渡すマーカーの情報。JSON にして地図の要素の {@code data-spots} 属性に入れる。
 *
 * @param id 識別子（UUID の文字列）
 * @param name 名前
 * @param latitude 緯度（度）
 * @param longitude 経度（度）
 * @param typeLabel 種別の日本語の表記
 * @param bearingDeg 海側の方位（0〜359）
 * @param editPath 編集画面のパス
 */
record SpotMapMarker(
        String id, String name, double latitude, double longitude, String typeLabel, int bearingDeg, String editPath) {

    static SpotMapMarker from(SpotView spot) {
        String id = spot.id().value().toString();
        return new SpotMapMarker(
                id,
                spot.name(),
                spot.location().latitude(),
                spot.location().longitude(),
                spot.type().label(),
                spot.seawardBearingDeg(),
                "/spots/" + id + "/edit");
    }
}
