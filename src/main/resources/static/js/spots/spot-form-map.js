// 登録・編集フォームの地図（要件 1.1、1.2、2.9、3.3〜3.5、5.1）。
// Leaflet 1.9.4（グローバルの L）を先に classic の <script> で読み込んでおき、このファイルは ES モジュールとして import する。
//
// 地図の状態は、緯度・経度・方位の入力欄の値から作る。新規、編集、検証エラーの再表示のどれでも、
// 欄に値があればマーカーと矢印を元の位置と向きで描く。地図の操作は、逆に入力欄へ書き戻す。
//
// 状態（design.md「地図による方位の指定（ブラウザの中）」）:
// - 位置なし: 地図のクリックでマーカーを置く。方位指定を選ぶと位置の指定を案内し、方位は変えない
// - 位置あり: クリックかドラッグで位置を移す
// - 方位指定のモード: 地図のクリックで位置を動かさず、位置からクリックした地点への方位を欄に入れてモードを抜ける。
//   ボタンをもう一度押すと取り消す
//
// E2E テストのために、地図の要素へ状態を data-* 属性で出す:
// data-has-marker（"true"/"false"）、data-arrow-deg（矢印の角度。矢印がなければ ""）、data-picking（"true"/"false"）。
// 案内の要素は hidden 属性の有無で表示を表す。

import { createBaseMap, showJapan } from "/js/core/base-map.js";
import { initialBearingDeg } from "/js/spots/geo.js";

/** 位置があるときの初期のズーム。 */
const SPOT_ZOOM = 13;

/** 方位の矢印のアイコンの一辺（px）。中心を釣り場の位置に合わせる。 */
const ARROW_SIZE = 96;

/** 入力欄の文字列を有限の数にする。空や数でないときは null。 */
function parseNumber(text) {
    const trimmed = text.trim();
    if (trimmed === "") {
        return null;
    }
    const value = Number(trimmed);
    return Number.isFinite(value) ? value : null;
}

/** 緯度・経度の欄から位置を読む。どちらかが数でないか、地球上の値でないときは null。 */
function readPosition(latitudeInput, longitudeInput) {
    const lat = parseNumber(latitudeInput.value);
    const lng = parseNumber(longitudeInput.value);
    if (lat === null || lng === null || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
        return null;
    }
    return { lat, lng };
}

/** 方位の欄から 0〜359 の整数を読む。それ以外は null（矢印を消す。要件 3.3）。 */
function readBearing(bearingInput) {
    const trimmed = bearingInput.value.trim();
    if (!/^\d{1,3}$/.test(trimmed)) {
        return null;
    }
    const value = Number(trimmed);
    return value <= 359 ? value : null;
}

/** 小数第6位までに丸めた文字列（35.1 は "35.1"、末尾の 0 は付けない）。 */
function formatCoordinate(value) {
    return String(Number(value.toFixed(6)));
}

/** 指定した角度に回した矢印のアイコン。中身は DOM で作り、HTML の文字列は使わない。 */
function arrowIcon(deg) {
    const needle = document.createElement("div");
    needle.className = "bearing-arrow-needle";
    needle.style.transform = `rotate(${deg}deg)`;
    return L.divIcon({
        className: "bearing-arrow",
        html: needle,
        iconSize: [ARROW_SIZE, ARROW_SIZE],
        iconAnchor: [ARROW_SIZE / 2, ARROW_SIZE / 2],
    });
}

/**
 * フォームの地図を作る。地図の要素の data-* 属性で、読み書きする入力欄と操作の要素の id を受け取る:
 * data-latitude-input、data-longitude-input、data-bearing-input、data-pick-button、data-pick-guidance、data-picking-hint。
 *
 * @param {HTMLElement} element 地図を置く要素
 * @returns {L.Map} 作った地図
 */
export function initSpotFormMap(element) {
    const byId = (name) => document.getElementById(element.dataset[name]);
    const latitudeInput = byId("latitudeInput");
    const longitudeInput = byId("longitudeInput");
    const bearingInput = byId("bearingInput");
    const pickButton = byId("pickButton");
    const pickGuidance = byId("pickGuidance");
    const pickingHint = byId("pickingHint");

    const map = createBaseMap(element);
    let marker = null;
    let arrow = null;
    let picking = false;

    function showMarkerAt(position) {
        if (marker === null) {
            marker = L.marker(position, { draggable: true });
            marker.on("dragend", () => {
                writePosition(marker.getLatLng());
                redrawArrow();
            });
            marker.addTo(map);
        } else {
            marker.setLatLng(position);
        }
        element.dataset.hasMarker = "true";
    }

    function removeMarker() {
        if (marker !== null) {
            marker.remove();
            marker = null;
        }
        element.dataset.hasMarker = "false";
    }

    /** 地図の位置を小数第6位までに丸めて緯度・経度の欄に入れ、マーカーをその値に合わせる（要件 1.1、1.2）。 */
    function writePosition(latlng) {
        const wrapped = latlng.wrap();
        latitudeInput.value = formatCoordinate(wrapped.lat);
        longitudeInput.value = formatCoordinate(wrapped.lng);
        showMarkerAt(readPosition(latitudeInput, longitudeInput));
        pickGuidance.hidden = true;
    }

    /** 方位の欄の値が 0〜359 の整数で位置もあるときだけ矢印を描き、それ以外は消す（要件 3.3）。 */
    function redrawArrow() {
        const deg = readBearing(bearingInput);
        if (marker === null || deg === null) {
            if (arrow !== null) {
                arrow.remove();
                arrow = null;
            }
            element.dataset.arrowDeg = "";
            return;
        }
        if (arrow === null) {
            arrow = L.marker(marker.getLatLng(), {
                icon: arrowIcon(deg),
                interactive: false,
                keyboard: false,
                zIndexOffset: -1000,
            }).addTo(map);
        } else {
            arrow.setLatLng(marker.getLatLng());
            arrow.setIcon(arrowIcon(deg));
        }
        element.dataset.arrowDeg = String(deg);
    }

    function setPicking(next) {
        picking = next;
        element.dataset.picking = String(next);
        element.classList.toggle("map-picking", next);
        pickButton.setAttribute("aria-pressed", String(next));
        pickingHint.hidden = !next;
    }

    /** 緯度・経度の欄を直接変えたときも、値が正しければマーカーを動かし、なければ消す。 */
    function syncPositionFromInputs() {
        const position = readPosition(latitudeInput, longitudeInput);
        if (position === null) {
            removeMarker();
            if (picking) {
                setPicking(false);
            }
        } else {
            showMarkerAt(position);
            pickGuidance.hidden = true;
        }
        redrawArrow();
        return position;
    }

    map.on("click", (event) => {
        if (picking) {
            // 方位指定のモードでは位置を動かさず、位置からクリックした地点への方位を欄に入れる（要件 3.4）
            if (marker !== null) {
                bearingInput.value = String(initialBearingDeg(marker.getLatLng(), event.latlng.wrap()));
            }
            setPicking(false);
            redrawArrow();
            return;
        }
        writePosition(event.latlng);
        redrawArrow();
    });

    pickButton.addEventListener("click", () => {
        if (picking) {
            setPicking(false);
            return;
        }
        if (marker === null) {
            // 位置が未指定なら案内を出し、方位は変えない（要件 3.5）
            pickGuidance.hidden = false;
            return;
        }
        pickGuidance.hidden = true;
        setPicking(true);
    });

    for (const input of [latitudeInput, longitudeInput]) {
        input.addEventListener("input", syncPositionFromInputs);
        input.addEventListener("change", () => {
            if (syncPositionFromInputs() !== null) {
                map.panTo(marker.getLatLng());
            }
        });
    }
    bearingInput.addEventListener("input", redrawArrow);

    // 入力欄の値から初期の状態を作る（新規、編集、検証エラーの再表示。要件 2.9、5.1）
    const initial = readPosition(latitudeInput, longitudeInput);
    if (initial === null) {
        showJapan(map);
    } else {
        map.setView(initial, SPOT_ZOOM);
    }
    setPicking(false);
    syncPositionFromInputs();
    pickButton.hidden = false;
    return map;
}
