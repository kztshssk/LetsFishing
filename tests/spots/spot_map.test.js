// SpotMapScript (app/spots/static/spot_map.js) の Node 単体テスト。
// 対象要件: 1.1, 1.2, 2.9, 3.3, 3.4, 3.5, 4.2, 4.3, 8.3, 8.4
// 実行: node --test tests/spots/
// ブラウザでの実地確認は 6.2 の E2E で行う。ここでは純粋関数と、
// 最小限の Leaflet / DOM の偽物を使った振る舞いを確認する。
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const SCRIPT = path.join(__dirname, "..", "..", "app", "spots", "static", "spot_map.js");

function loadSpotMap() {
  delete require.cache[require.resolve(SCRIPT)];
  return require(SCRIPT);
}

// ---------------------------------------------------------------- 偽 Leaflet

function makeFakeLeaflet() {
  const log = { maps: [], tileLayers: [], markers: [], polylines: [] };

  function evented(obj) {
    obj.handlers = {};
    obj.on = function (name, fn) {
      (obj.handlers[name] = obj.handlers[name] || []).push(fn);
      return obj;
    };
    obj.fire = function (name, ev) {
      (obj.handlers[name] || []).forEach((fn) => fn(ev || {}));
      return obj;
    };
    return obj;
  }

  const L = {
    map(elementId, options) {
      const m = evented({
        elementId,
        options,
        view: null,
        bounds: null,
        layers: [],
        setView(center, zoom) {
          m.view = { center, zoom };
          return m;
        },
        fitBounds(bounds, opts) {
          m.bounds = { bounds, opts };
          return m;
        },
        addLayer(layer) {
          m.layers.push(layer);
          return m;
        },
        removeLayer(layer) {
          m.layers = m.layers.filter((l) => l !== layer);
          return m;
        },
        getContainer() {
          return { style: {} };
        },
      });
      log.maps.push(m);
      return m;
    },
    tileLayer(url, options) {
      const t = {
        url,
        options,
        addTo(map) {
          map.addLayer(t);
          return t;
        },
      };
      log.tileLayers.push(t);
      return t;
    },
    marker(latlng, options) {
      const mk = evented({
        latlng: { lat: latlng[0], lng: latlng[1] },
        options,
        popup: null,
        addTo(map) {
          map.addLayer(mk);
          return mk;
        },
        setLatLng(ll) {
          mk.latlng = Array.isArray(ll) ? { lat: ll[0], lng: ll[1] } : { lat: ll.lat, lng: ll.lng };
          return mk;
        },
        getLatLng() {
          return mk.latlng;
        },
        bindPopup(content) {
          mk.popup = content;
          return mk;
        },
      });
      log.markers.push(mk);
      return mk;
    },
    polyline(latlngs, options) {
      const p = {
        latlngs,
        options,
        addTo(map) {
          map.addLayer(p);
          return p;
        },
        setLatLngs(ll) {
          p.latlngs = ll;
          return p;
        },
      };
      log.polylines.push(p);
      return p;
    },
    latLngBounds(latlngs) {
      return { latlngs };
    },
  };
  return { L, log };
}

// ---------------------------------------------------------------- 偽 DOM

function makeElement(id, value) {
  const el = {
    id,
    value: value === undefined ? "" : value,
    textContent: "",
    hidden: false,
    attrs: {},
    listeners: {},
    addEventListener(name, fn) {
      (el.listeners[name] = el.listeners[name] || []).push(fn);
    },
    dispatch(name) {
      (el.listeners[name] || []).forEach((fn) => fn({ target: el, preventDefault() {} }));
    },
    setAttribute(k, v) {
      el.attrs[k] = String(v);
    },
    removeAttribute(k) {
      delete el.attrs[k];
    },
  };
  return el;
}

function makeFakeDocument(elements) {
  return {
    getElementById(id) {
      return Object.prototype.hasOwnProperty.call(elements, id) ? elements[id] : null;
    },
  };
}

function formFixture(initial) {
  const init = initial || {};
  const els = {
    "spot-form-map": makeElement("spot-form-map"),
    lat: makeElement("lat", init.lat),
    lon: makeElement("lon", init.lon),
    sea_bearing_deg: makeElement("sea_bearing_deg", init.bearing),
    "pick-bearing": makeElement("pick-bearing"),
    "map-guidance": makeElement("map-guidance"),
  };
  els["map-guidance"].hidden = true;
  return els;
}

function withEnv(L, document, fn) {
  const prevL = global.L;
  const prevDoc = global.document;
  global.L = L;
  global.document = document;
  try {
    return fn(loadSpotMap());
  } finally {
    global.L = prevL;
    global.document = prevDoc;
  }
}

const FORM_CONFIG = {
  mapId: "spot-form-map",
  latInputId: "lat",
  lonInputId: "lon",
  bearingInputId: "sea_bearing_deg",
  pickBearingButtonId: "pick-bearing",
  guidanceId: "map-guidance",
};

// ---------------------------------------------------------------- computeBearingDeg

test("Node で DOM なしに読み込め、computeBearingDeg を公開する", () => {
  const SpotMap = loadSpotMap();
  assert.equal(typeof SpotMap.computeBearingDeg, "function");
  assert.equal(typeof SpotMap.createBaseMap, "function");
  assert.equal(typeof SpotMap.initSpotFormMap, "function");
  assert.equal(typeof SpotMap.initSpotListMap, "function");
});

test("computeBearingDeg: 東西南北の基本方位", () => {
  const { computeBearingDeg } = loadSpotMap();
  assert.equal(computeBearingDeg(35, 139, 36, 139), 0); // 北
  assert.equal(computeBearingDeg(35, 139, 34, 139), 180); // 南
  assert.equal(computeBearingDeg(0, 139, 0, 140), 90); // 赤道上の東
  assert.equal(computeBearingDeg(0, 139, 0, 138), 270); // 赤道上の西
  assert.equal(computeBearingDeg(35, 139, 35, 139.01), 90); // 近距離の真東
  assert.equal(computeBearingDeg(35, 139, 35, 138.99), 270); // 近距離の真西
});

test("computeBearingDeg: 斜め方向は大圏初期方位を四捨五入した整数", () => {
  const { computeBearingDeg } = loadSpotMap();
  const ne = computeBearingDeg(35, 139, 35.01, 139.01);
  assert.ok(ne >= 38 && ne <= 40, `北東の方位 ${ne}`);
  const sw = computeBearingDeg(35, 139, 34.99, 138.99);
  assert.ok(sw >= 218 && sw <= 220, `南西の方位 ${sw}`);
  // 大圏初期方位: 東京 → サンフランシスコ はおよそ 54°
  assert.equal(computeBearingDeg(35.68, 139.77, 37.77, -122.42), 54);
});

test("computeBearingDeg: 360 に丸まる値は 0 にし、常に 0..359 の整数", () => {
  const { computeBearingDeg } = loadSpotMap();
  assert.equal(computeBearingDeg(35, 139, 36, 138.999), 0);
  for (let i = 0; i < 360; i += 7) {
    const rad = (i * Math.PI) / 180;
    const b = computeBearingDeg(35, 139, 35 + 0.01 * Math.cos(rad), 139 + 0.01 * Math.sin(rad));
    assert.ok(Number.isInteger(b), `整数でない: ${b}`);
    assert.ok(b >= 0 && b <= 359, `範囲外: ${b}`);
  }
});

// ---------------------------------------------------------------- createBaseMap

test("createBaseMap: OSM 標準タイル、帰属表示、日本全体の初期表示", () => {
  const { L, log } = makeFakeLeaflet();
  withEnv(L, makeFakeDocument({}), (SpotMap) => {
    const map = SpotMap.createBaseMap("m");
    assert.equal(map.elementId, "m");
    assert.deepEqual(map.view, { center: [36.5, 137.0], zoom: 5 });
    assert.equal(log.tileLayers.length, 1);
    const tile = log.tileLayers[0];
    assert.equal(tile.url, "https://tile.openstreetmap.org/{z}/{x}/{y}.png");
    assert.equal(tile.options.maxZoom, 19);
    assert.match(tile.options.attribution, /© OpenStreetMap contributors/);
    assert.match(tile.options.attribution, /https:\/\/www\.openstreetmap\.org\/copyright/);
    assert.ok(map.layers.includes(tile));
  });
});

// ---------------------------------------------------------------- initSpotFormMap

test("フォーム地図: クリックでマーカー設置と緯度経度欄への反映 (1.1)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture();
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    assert.equal(log.markers.length, 0);
    ctl.map.fire("click", { latlng: { lat: 35.123456789, lng: 139.987654321 } });
    assert.equal(log.markers.length, 1);
    assert.equal(log.markers[0].options.draggable, true);
    assert.equal(els.lat.value, "35.123457");
    assert.equal(els.lon.value, "139.987654");
    // 2回目のクリックは同じマーカーを移動する
    ctl.map.fire("click", { latlng: { lat: 34.5, lng: 135.5 } });
    assert.equal(log.markers.length, 1);
    assert.equal(els.lat.value, "34.500000");
    assert.equal(els.lon.value, "135.500000");
  });
});

test("フォーム地図: マーカーのドラッグで緯度経度欄を更新 (1.2)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture();
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    ctl.map.fire("click", { latlng: { lat: 35, lng: 139 } });
    const mk = log.markers[0];
    mk.setLatLng({ lat: 33.25, lng: 131.75 });
    mk.fire("dragend", {});
    assert.equal(els.lat.value, "33.250000");
    assert.equal(els.lon.value, "131.750000");
  });
});

test("フォーム地図: 方位入力で矢印を描画・再描画する (3.3)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture();
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    ctl.map.fire("click", { latlng: { lat: 35, lng: 139 } });
    els.sea_bearing_deg.value = "90";
    els.sea_bearing_deg.dispatch("input");
    assert.equal(log.polylines.length, 1);
    const arrow = log.polylines[0];
    assert.ok(ctl.map.layers.includes(arrow));
    const shaft = arrow.latlngs[0];
    assert.deepEqual(shaft[0], [35, 139]);
    // 東向き: 先端は東（経度が大きく緯度はほぼ同じ）
    assert.ok(shaft[1][1] > 139);
    assert.ok(Math.abs(shaft[1][0] - 35) < 0.001);
    assert.equal(SpotMap.computeBearingDeg(35, 139, shaft[1][0], shaft[1][1]), 90);

    els.sea_bearing_deg.value = "180";
    els.sea_bearing_deg.dispatch("input");
    const shaft2 = ctl.map.layers.filter((l) => log.polylines.includes(l))[0].latlngs[0];
    assert.ok(shaft2[1][0] < 35);
    assert.equal(ctl.map.layers.filter((l) => log.polylines.includes(l)).length, 1);

    // 不正な値では矢印を消す
    els.sea_bearing_deg.value = "abc";
    els.sea_bearing_deg.dispatch("input");
    assert.equal(ctl.map.layers.filter((l) => log.polylines.includes(l)).length, 0);
  });
});

test("フォーム地図: 方位指定モード後のクリックで方位を算出して反映 (3.4)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture();
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    ctl.map.fire("click", { latlng: { lat: 35, lng: 139 } });
    els["pick-bearing"].dispatch("click");
    assert.equal(els["pick-bearing"].attrs["aria-pressed"], "true");
    assert.equal(els["map-guidance"].hidden, false);
    ctl.map.fire("click", { latlng: { lat: 35, lng: 139.01 } });
    assert.equal(els.sea_bearing_deg.value, "90");
    // 位置は変わらない
    assert.equal(els.lat.value, "35.000000");
    assert.equal(els.lon.value, "139.000000");
    assert.equal(log.markers[0].getLatLng().lng, 139);
    // 矢印が描画される
    assert.equal(ctl.map.layers.filter((l) => log.polylines.includes(l)).length, 1);
    // モードは1回で解除され、次のクリックは位置の移動になる
    assert.equal(els["pick-bearing"].attrs["aria-pressed"], "false");
    ctl.map.fire("click", { latlng: { lat: 34, lng: 138 } });
    assert.equal(els.lat.value, "34.000000");
    assert.equal(els.sea_bearing_deg.value, "90");
  });
});

test("フォーム地図: 位置未指定で方位指定を選ぶと案内だけを表示する (3.5)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture({ bearing: "45" });
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    els["pick-bearing"].dispatch("click");
    assert.equal(els["map-guidance"].hidden, false);
    assert.match(els["map-guidance"].textContent, /位置/);
    assert.notEqual(els["pick-bearing"].attrs["aria-pressed"], "true");
    assert.equal(els.sea_bearing_deg.value, "45");
    assert.equal(log.polylines.length, 0);
    // 次のクリックは通常どおり位置指定になる（方位は変わらない）
    ctl.map.fire("click", { latlng: { lat: 35, lng: 139 } });
    assert.equal(els.lat.value, "35.000000");
    assert.equal(els.sea_bearing_deg.value, "45");
  });
});

test("フォーム地図: 既存値からマーカーと矢印を復元する (2.9)", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture({ lat: "34.25", lon: "133.5", bearing: "200" });
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    assert.equal(log.markers.length, 1);
    assert.deepEqual(log.markers[0].getLatLng(), { lat: 34.25, lng: 133.5 });
    assert.ok(ctl.map.layers.includes(log.markers[0]));
    assert.equal(ctl.map.layers.filter((l) => log.polylines.includes(l)).length, 1);
    assert.deepEqual(ctl.map.view.center, [34.25, 133.5]);
    // 既存値は書き換えない
    assert.equal(els.lat.value, "34.25");
    assert.equal(els.lon.value, "133.5");
  });
});

test("フォーム地図: 位置が空・不正なら日本全体のままでマーカーを置かない", () => {
  const { L, log } = makeFakeLeaflet();
  const els = formFixture({ lat: "", lon: "abc", bearing: "90" });
  withEnv(L, makeFakeDocument(els), (SpotMap) => {
    const ctl = SpotMap.initSpotFormMap(FORM_CONFIG);
    assert.equal(log.markers.length, 0);
    assert.equal(log.polylines.length, 0);
    assert.deepEqual(ctl.map.view, { center: [36.5, 137.0], zoom: 5 });
  });
});

// ---------------------------------------------------------------- initSpotListMap

test("一覧地図: 全マーカーを表示し全件が収まる範囲に合わせる (4.2)", () => {
  const { L, log } = makeFakeLeaflet();
  withEnv(L, makeFakeDocument({}), (SpotMap) => {
    const spots = [
      { id: 1, name: "A堤防", lat: 35, lon: 139, spot_type_label: "堤防", sea_bearing_deg: 180, edit_url: "/spots/1/edit" },
      { id: 2, name: "B磯", lat: 33, lon: 131, spot_type_label: "磯", sea_bearing_deg: 90, edit_url: "/spots/2/edit" },
    ];
    const map = SpotMap.initSpotListMap("spot-list-map", spots);
    assert.equal(map.elementId, "spot-list-map");
    assert.equal(log.markers.length, 2);
    assert.ok(log.markers.every((m) => map.layers.includes(m)));
    assert.deepEqual(map.bounds.bounds.latlngs, [
      [35, 139],
      [33, 131],
    ]);
  });
});

test("一覧地図: ポップアップに名前・種別・方位・編集リンク (4.3) を安全に表示する", () => {
  const { L, log } = makeFakeLeaflet();
  withEnv(L, makeFakeDocument({}), (SpotMap) => {
    SpotMap.initSpotListMap("m", [
      { id: 7, name: "<b>X&Y</b>", lat: 35, lon: 139, spot_type_label: "サーフ", sea_bearing_deg: 135, edit_url: "/spots/7/edit" },
    ]);
    const html = log.markers[0].popup;
    assert.match(html, /&lt;b&gt;X&amp;Y&lt;\/b&gt;/);
    assert.doesNotMatch(html, /<b>X/);
    assert.match(html, /サーフ/);
    assert.match(html, /135°/);
    assert.match(html, /href="\/spots\/7\/edit"/);
    assert.match(html, /編集/);
  });
});

test("一覧地図: 0件なら日本全体を表示する", () => {
  const { L, log } = makeFakeLeaflet();
  withEnv(L, makeFakeDocument({}), (SpotMap) => {
    const map = SpotMap.initSpotListMap("m", []);
    assert.equal(log.markers.length, 0);
    assert.equal(map.bounds, null);
    assert.deepEqual(map.view, { center: [36.5, 137.0], zoom: 5 });
  });
});

test("一覧地図: 1件でも拡大しすぎないよう fitBounds に最大ズームを指定する", () => {
  const { L } = makeFakeLeaflet();
  withEnv(L, makeFakeDocument({}), (SpotMap) => {
    const map = SpotMap.initSpotListMap("m", [
      { id: 1, name: "A", lat: 35, lon: 139, spot_type_label: "堤防", sea_bearing_deg: 0, edit_url: "/spots/1/edit" },
    ]);
    assert.deepEqual(map.bounds.bounds.latlngs, [[35, 139]]);
    assert.ok(Number.isInteger(map.bounds.opts.maxZoom));
    assert.ok(map.bounds.opts.maxZoom <= 19);
  });
});
