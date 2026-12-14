// 一覧画面の地図（要件 4.2、4.3、4.4）。
// Leaflet 1.9.4（グローバルの L）を先に classic の <script> で読み込んでおき、このファイルは ES モジュールとして import する。
//
// 地図の要素の data-spots に、サーバーが SpotMapMarker の JSON（id、name、latitude、longitude、typeLabel、
// bearingDeg、editPath）の配列を入れておく。各釣り場にマーカーを置き、表示の範囲を決める:
// - 0件: 日本全体
// - 1件: その地点をズーム 12
// - 2件以上: 全マーカーが収まる範囲
//
// ポップアップの中身は DOM と textContent で組み立て、利用者が入力した名前を HTML として解釈させない。
// E2E テストのために、置いたマーカーの数を地図の要素の data-marker-count に出す。

import { createBaseMap, showJapan } from "/js/core/base-map.js";

/** 1件だけのときのズーム。 */
const SINGLE_SPOT_ZOOM = 12;

/** 全マーカーを収めるときの地図の縁の余白（px）。 */
const FIT_PADDING = [24, 24];

/** マーカーのポップアップの中身。名前・種別・方位・編集画面へのリンクを DOM で作る。 */
function popupContent(spot) {
    const container = document.createElement("div");
    container.className = "spot-popup";

    const name = document.createElement("strong");
    name.className = "spot-popup-name";
    name.textContent = spot.name;

    const type = document.createElement("div");
    type.className = "spot-popup-type";
    type.textContent = spot.typeLabel;

    const bearing = document.createElement("div");
    bearing.className = "spot-popup-bearing";
    bearing.textContent = `海側の方位 ${spot.bearingDeg}°`;

    const edit = document.createElement("a");
    edit.className = "spot-popup-edit";
    // editPath はサーバーが釣り場の識別子から作るパス
    edit.href = spot.editPath;
    edit.textContent = "編集する";

    container.append(name, type, bearing, edit);
    return container;
}

/**
 * 一覧の地図を作り、data-spots の釣り場ごとにマーカーとポップアップを置く。
 *
 * @param {HTMLElement} element 地図を置く要素（data-spots に SpotMapMarker の JSON の配列）
 * @returns {L.Map} 作った地図
 */
export function initSpotListMap(element) {
    const map = createBaseMap(element);
    const spots = JSON.parse(element.dataset.spots || "[]");

    const points = spots.map((spot) => {
        const point = [spot.latitude, spot.longitude];
        // title は Leaflet が属性として設定する（HTML として解釈されない）。支援技術向けの名前にもなる
        L.marker(point, { title: spot.name, alt: spot.name })
            .bindPopup(popupContent(spot))
            .addTo(map);
        return point;
    });

    if (points.length === 0) {
        showJapan(map);
    } else if (points.length === 1) {
        map.setView(points[0], SINGLE_SPOT_ZOOM);
    } else {
        map.fitBounds(L.latLngBounds(points), { padding: FIT_PADDING });
    }

    element.dataset.markerCount = String(points.length);
    return map;
}
