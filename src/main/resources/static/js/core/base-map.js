// 地図の共通部品（要件 4.4、8.3、8.4）。
// Leaflet 1.9.4（グローバルの L）を先に classic の <script> で読み込んでおき、このファイルは ES モジュールとして import する。
// タイルは Leaflet の標準の TileLayer で、表示範囲に必要な分だけを取得する。タイルを前もって集めるプラグインは使わない。

/** OSM の標準のタイル。 */
const OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

/** 地図上に出す OSM の出典（要件 8.3）。 */
const OSM_ATTRIBUTION = '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>';

/** 日本全体（緯度 20〜46、経度 122〜154）。[[南, 西], [北, 東]] */
export const JAPAN_BOUNDS = Object.freeze([[20, 122], [46, 154]]);

/**
 * 要素に Leaflet の地図を作り、OSM のタイルと出典を載せる。
 * 初期化が済んだら、E2E テストのために要素へ data-map-ready="true" を付ける。
 *
 * @param {HTMLElement} element 地図を置く要素
 * @param {object} [options] L.map に渡す追加の設定
 * @returns {L.Map} 作った地図
 */
export function createBaseMap(element, options = {}) {
    const map = L.map(element, options);
    L.tileLayer(OSM_TILE_URL, {
        maxZoom: 19,
        attribution: OSM_ATTRIBUTION,
    }).addTo(map);
    element.dataset.mapReady = "true";
    return map;
}

/**
 * 日本全体が見える範囲を表示する（要件 4.4）。
 *
 * @param {L.Map} map 表示を変える地図
 * @returns {L.Map} 同じ地図
 */
export function showJapan(map) {
    return map.fitBounds(JAPAN_BOUNDS);
}
