/*
 * SpotMapScript: 釣り場の地図表示と、位置・海側の方位の入力補助。
 *
 * 公開 API（ブラウザではグローバル `SpotMap` 名前空間、Node では module.exports）:
 *   - SpotMap.createBaseMap(elementId)
 *   - SpotMap.initSpotFormMap(config)
 *   - SpotMap.initSpotListMap(elementId, spots)
 *   - SpotMap.computeBearingDeg(lat1, lon1, lat2, lon2) -> 0..359 の整数
 *
 * 前提: Leaflet 1.9.4（グローバル `L`）を先に読み込む。
 * タイルは OSM 標準タイルを L.tileLayer の既定動作（表示範囲＋既定バッファ）でのみ取得し、
 * 先読みや端末への保存の仕組みは使わない（要件 8.4）。
 */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.SpotMap = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  var ATTRIBUTION_TEXT = "© OpenStreetMap contributors";
  var TILE_ATTRIBUTION =
    '<a href="https://www.openstreetmap.org/copyright">' + ATTRIBUTION_TEXT + "</a>";
  var JAPAN_CENTER = [36.5, 137.0];
  var JAPAN_ZOOM = 5;
  var MAX_ZOOM = 19;
  var LIST_FIT_MAX_ZOOM = 13;
  var ARROW_LENGTH_M = 500;
  var ARROW_HEAD_M = 120;
  var ARROW_HEAD_ANGLE_DEG = 150;
  var EARTH_RADIUS_M = 6371008.8;
  var COORD_DIGITS = 6;

  var MSG_NEED_POSITION = "先に地図をクリックして釣り場の位置を指定してください。";
  var MSG_PICK_BEARING =
    "地図上の海側の地点をクリックしてください（Esc キーで取り消し）。";

  function toRad(deg) {
    return (deg * Math.PI) / 180;
  }

  function toDeg(rad) {
    return (rad * 180) / Math.PI;
  }

  /**
   * 地点1から地点2への大圏初期方位を、北=0・時計回りの 0〜359 の整数度で返す。
   * 四捨五入し、360 は 0 とする。
   */
  function computeBearingDeg(lat1, lon1, lat2, lon2) {
    var phi1 = toRad(lat1);
    var phi2 = toRad(lat2);
    var dLambda = toRad(lon2 - lon1);
    var y = Math.sin(dLambda) * Math.cos(phi2);
    var x = Math.cos(phi1) * Math.sin(phi2) - Math.sin(phi1) * Math.cos(phi2) * Math.cos(dLambda);
    var deg = toDeg(Math.atan2(y, x));
    var rounded = Math.round(((deg % 360) + 360) % 360);
    return rounded % 360;
  }

  /** 地点から方位・距離だけ進んだ地点 [lat, lon] を返す（大圏）。 */
  function destinationPoint(lat, lon, bearingDeg, distanceM) {
    var delta = distanceM / EARTH_RADIUS_M;
    var theta = toRad(bearingDeg);
    var phi1 = toRad(lat);
    var lambda1 = toRad(lon);
    var phi2 = Math.asin(
      Math.sin(phi1) * Math.cos(delta) + Math.cos(phi1) * Math.sin(delta) * Math.cos(theta)
    );
    var lambda2 =
      lambda1 +
      Math.atan2(
        Math.sin(theta) * Math.sin(delta) * Math.cos(phi1),
        Math.cos(delta) - Math.sin(phi1) * Math.sin(phi2)
      );
    return [toDeg(phi2), toDeg(lambda2)];
  }

  /** 矢印の折れ線（[軸, 矢じり]）を返す。軸の始点は釣り場の位置。 */
  function arrowLatLngs(lat, lon, bearingDeg) {
    var tip = destinationPoint(lat, lon, bearingDeg, ARROW_LENGTH_M);
    var left = destinationPoint(tip[0], tip[1], bearingDeg + ARROW_HEAD_ANGLE_DEG, ARROW_HEAD_M);
    var right = destinationPoint(tip[0], tip[1], bearingDeg - ARROW_HEAD_ANGLE_DEG, ARROW_HEAD_M);
    return [
      [[lat, lon], tip],
      [left, tip, right],
    ];
  }

  function parseCoord(value) {
    if (value === null || value === undefined) return null;
    var s = String(value).trim();
    if (s === "") return null;
    var n = Number(s);
    return Number.isFinite(n) ? n : null;
  }

  function parseBearing(value) {
    if (value === null || value === undefined) return null;
    var s = String(value).trim();
    if (!/^\d+$/.test(s)) return null;
    var n = Number(s);
    return n >= 0 && n <= 359 ? n : null;
  }

  function escapeHtml(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getEl(id) {
    if (!id || typeof document === "undefined") return null;
    return document.getElementById(id);
  }

  /** OSM 標準タイルと帰属表示を持つ地図を作り、日本全体を表示する（8.3、8.4）。 */
  function createBaseMap(elementId) {
    var map = L.map(elementId);
    L.tileLayer(TILE_URL, {
      maxZoom: MAX_ZOOM,
      attribution: TILE_ATTRIBUTION,
    }).addTo(map);
    map.setView(JAPAN_CENTER, JAPAN_ZOOM);
    return map;
  }

  /**
   * 新規登録・編集フォームの地図を初期化する。
   *
   * config（いずれも要素 ID。括弧内は省略時の既定値）:
   *   mapId ("spot-form-map"), latInputId ("lat"), lonInputId ("lon"),
   *   bearingInputId ("sea_bearing_deg"), pickBearingButtonId ("pick-bearing"),
   *   guidanceId ("map-guidance")
   * 戻り値: { map, getPosition(), redrawArrow() }
   */
  function initSpotFormMap(config) {
    var cfg = config || {};
    var map = createBaseMap(cfg.mapId || "spot-form-map");
    var latInput = getEl(cfg.latInputId || "lat");
    var lonInput = getEl(cfg.lonInputId || "lon");
    var bearingInput = getEl(cfg.bearingInputId || "sea_bearing_deg");
    var pickButton = getEl(cfg.pickBearingButtonId || "pick-bearing");
    var guidance = getEl(cfg.guidanceId || "map-guidance");

    var marker = null;
    var arrow = null;
    var pickingBearing = false;

    if (guidance && guidance.setAttribute) {
      guidance.setAttribute("role", "status");
      guidance.setAttribute("aria-live", "polite");
    }

    function showGuidance(text) {
      if (!guidance) return;
      guidance.textContent = text;
      guidance.hidden = false;
    }

    function hideGuidance() {
      if (!guidance) return;
      guidance.textContent = "";
      guidance.hidden = true;
    }

    function setPicking(on) {
      pickingBearing = on;
      if (pickButton && pickButton.setAttribute) {
        pickButton.setAttribute("aria-pressed", on ? "true" : "false");
      }
      if (on) {
        showGuidance(MSG_PICK_BEARING);
      } else {
        hideGuidance();
      }
    }

    function getPosition() {
      if (!marker) return null;
      var ll = marker.getLatLng();
      return { lat: ll.lat, lng: ll.lng };
    }

    function writePosition(lat, lng) {
      if (latInput) latInput.value = Number(lat).toFixed(COORD_DIGITS);
      if (lonInput) lonInput.value = Number(lng).toFixed(COORD_DIGITS);
    }

    function redrawArrow() {
      var pos = getPosition();
      var bearing = bearingInput ? parseBearing(bearingInput.value) : null;
      if (!pos || bearing === null) {
        if (arrow) {
          map.removeLayer(arrow);
          arrow = null;
        }
        return;
      }
      var latlngs = arrowLatLngs(pos.lat, pos.lng, bearing);
      if (arrow) {
        arrow.setLatLngs(latlngs);
      } else {
        arrow = L.polyline(latlngs, { color: "#d9480f", weight: 4, interactive: false }).addTo(
          map
        );
      }
    }

    function placeMarker(lat, lng) {
      if (marker) {
        marker.setLatLng([lat, lng]);
        return;
      }
      marker = L.marker([lat, lng], {
        draggable: true,
        keyboard: true,
        title: "釣り場の位置（ドラッグで移動）",
        alt: "釣り場の位置",
      }).addTo(map);
      marker.on("dragend", function () {
        var ll = marker.getLatLng();
        writePosition(ll.lat, ll.lng);
        redrawArrow();
      });
    }

    map.on("click", function (ev) {
      var ll = ev.latlng;
      if (pickingBearing) {
        var pos = getPosition();
        setPicking(false);
        if (!pos) {
          showGuidance(MSG_NEED_POSITION);
          return;
        }
        if (bearingInput) {
          bearingInput.value = String(computeBearingDeg(pos.lat, pos.lng, ll.lat, ll.lng));
        }
        redrawArrow();
        return;
      }
      placeMarker(ll.lat, ll.lng);
      writePosition(ll.lat, ll.lng);
      hideGuidance();
      redrawArrow();
    });

    if (bearingInput) {
      bearingInput.addEventListener("input", redrawArrow);
      bearingInput.addEventListener("change", redrawArrow);
    }

    if (pickButton) {
      if (pickButton.setAttribute) pickButton.setAttribute("aria-pressed", "false");
      pickButton.addEventListener("click", function (ev) {
        if (ev && ev.preventDefault) ev.preventDefault();
        if (!getPosition()) {
          // 位置が未指定なら案内だけを出し、方位は変更しない（3.5）。
          pickingBearing = false;
          if (pickButton.setAttribute) pickButton.setAttribute("aria-pressed", "false");
          showGuidance(MSG_NEED_POSITION);
          return;
        }
        setPicking(!pickingBearing);
      });
    }

    if (typeof document !== "undefined" && document && document.addEventListener) {
      document.addEventListener("keydown", function (ev) {
        if (pickingBearing && ev && (ev.key === "Escape" || ev.key === "Esc")) {
          setPicking(false);
        }
      });
    }

    // 既存値（編集時・422 再表示時）からマーカーと矢印を復元する（2.9）。
    var initLat = latInput ? parseCoord(latInput.value) : null;
    var initLon = lonInput ? parseCoord(lonInput.value) : null;
    if (initLat !== null && initLon !== null) {
      placeMarker(initLat, initLon);
      map.setView([initLat, initLon], 13);
      redrawArrow();
    }

    return { map: map, getPosition: getPosition, redrawArrow: redrawArrow };
  }

  function popupHtml(spot) {
    var bearing =
      spot.sea_bearing_deg === null || spot.sea_bearing_deg === undefined
        ? ""
        : escapeHtml(spot.sea_bearing_deg) + "°";
    return (
      '<div class="spot-popup">' +
      "<strong>" +
      escapeHtml(spot.name) +
      "</strong><br>" +
      "種別: " +
      escapeHtml(spot.spot_type_label) +
      "<br>" +
      "海側の方位: " +
      bearing +
      "<br>" +
      '<a href="' +
      escapeHtml(spot.edit_url) +
      '">編集</a>' +
      "</div>"
    );
  }

  /**
   * 一覧画面の地図を初期化する。
   * spots: [{ id, name, lat, lon, spot_type_label, sea_bearing_deg, edit_url }]
   * 全マーカーを表示して全件が収まる範囲に合わせる（4.2）。0件なら日本全体。
   */
  function initSpotListMap(elementId, spots) {
    var map = createBaseMap(elementId);
    var points = [];
    (spots || []).forEach(function (spot) {
      var lat = parseCoord(spot.lat);
      var lon = parseCoord(spot.lon);
      if (lat === null || lon === null) return;
      L.marker([lat, lon], { title: String(spot.name), alt: String(spot.name), keyboard: true })
        .addTo(map)
        .bindPopup(popupHtml(spot));
      points.push([lat, lon]);
    });
    if (points.length > 0) {
      map.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: LIST_FIT_MAX_ZOOM });
    }
    return map;
  }

  return {
    TILE_URL: TILE_URL,
    ATTRIBUTION_TEXT: ATTRIBUTION_TEXT,
    createBaseMap: createBaseMap,
    initSpotFormMap: initSpotFormMap,
    initSpotListMap: initSpotListMap,
    computeBearingDeg: computeBearingDeg,
  };
});
