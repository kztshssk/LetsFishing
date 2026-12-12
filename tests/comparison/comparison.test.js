// ComparisonScript (app/comparison/static/comparison.js) の Node 単体テスト。
// 対象要件: 11.4（3.6 の詳細パネルのエラー表示を含む）
// 実行: node --test tests/comparison/comparison.test.js
// ブラウザでの実地確認は任意の E2E で行う。ここでは最小の偽 DOM と偽 htmx を使い、
// htmx が document に届けるイベントの detail を模して振る舞いを確認する。
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const SCRIPT = path.join(__dirname, "..", "..", "app", "comparison", "static", "comparison.js");

function loadComparison() {
  delete require.cache[require.resolve(SCRIPT)];
  return require(SCRIPT);
}

// ---------------------------------------------------------------- 偽 DOM

class FakeElement {
  constructor(doc, tagName) {
    this.ownerDocument = doc;
    this.tagName = tagName.toUpperCase();
    this.attributes = new Map();
    this.children = [];
    this.parentNode = null;
    this._text = "";
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((n) => classes.add(n)),
      remove: (...names) => names.forEach((n) => classes.delete(n)),
      contains: (name) => classes.has(name),
      toString: () => Array.from(classes).join(" "),
    };
    this.listeners = {};
  }
  get id() {
    return this.getAttribute("id") || "";
  }
  set id(value) {
    this.setAttribute("id", value);
  }
  set className(value) {
    String(value)
      .split(/\s+/)
      .filter(Boolean)
      .forEach((n) => this.classList.add(n));
  }
  get textContent() {
    return this._text + this.children.map((c) => c.textContent).join("");
  }
  set textContent(value) {
    this.children.forEach((c) => (c.parentNode = null));
    this.children = [];
    this._text = String(value);
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  hasAttribute(name) {
    return this.attributes.has(name);
  }
  appendChild(child) {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  replaceChildren(...nodes) {
    this.textContent = "";
    this._text = "";
    nodes.forEach((n) => this.appendChild(n));
  }
  closest(selector) {
    let el = this;
    while (el instanceof FakeElement) {
      if (matches(el, selector)) return el;
      el = el.parentNode;
    }
    return null;
  }
  querySelector(selector) {
    return this.descendants().find((e) => matches(e, selector)) || null;
  }
  descendants() {
    return this.children.flatMap((c) => [c, ...c.descendants()]);
  }
}

function matches(el, selector) {
  if (selector.startsWith("#")) return el.id === selector.slice(1);
  return selector
    .split(".")
    .filter(Boolean)
    .every((name) => el.classList.contains(name));
}

function makeDocument() {
  const doc = {
    listeners: {},
    addEventListener(name, fn) {
      (doc.listeners[name] = doc.listeners[name] || []).push(fn);
    },
    dispatch(name, detail) {
      const event = { type: name, detail };
      (doc.listeners[name] || []).forEach((fn) => fn(event));
      return event;
    },
    createElement(tag) {
      return new FakeElement(doc, tag);
    },
  };
  doc.body = new FakeElement(doc, "body");
  doc.getElementById = (id) => doc.body.descendants().find((el) => el.id === id) || null;
  doc.querySelectorAll = (selector) => doc.body.descendants().filter((el) => matches(el, selector));
  return doc;
}

function el(doc, tag, attrs, parent) {
  const e = doc.createElement(tag);
  Object.entries(attrs || {}).forEach(([k, v]) => {
    if (k === "class") e.className = v;
    else e.setAttribute(k, v);
  });
  if (parent) parent.appendChild(e);
  return e;
}

// 比較画面の枠（page.html）と一覧の 1 行 2 セルを模す
function makeFrame() {
  const doc = makeDocument();
  const grid = el(doc, "div", { id: "comparison-grid", class: "comparison-grid" }, doc.body);
  const placeholder = el(doc, "p", { class: "comparison-grid-placeholder" }, grid);
  placeholder.textContent = "一覧を読み込んでいます…";
  const detail = el(doc, "section", { id: "comparison-detail" }, doc.body);
  const row = el(doc, "tr", { class: "comparison-row" }, grid);
  const cells = [6, 9].map((hour) => {
    const td = el(doc, "td", { class: "comparison-cell", "data-hour": hour }, row);
    const button = el(doc, "button", { class: "comparison-cell-button band-good" }, td);
    return { td, button };
  });
  return { doc, grid, detail, cells };
}

function makeHtmx() {
  const processed = [];
  return {
    processed,
    process(element) {
      processed.push(element);
    },
  };
}

function install() {
  const ui = loadComparison();
  const frame = makeFrame();
  const htmx = makeHtmx();
  ui.install(frame.doc, () => htmx);
  return { ui, htmx, ...frame };
}

function gridErrorDetail(grid, overrides) {
  return {
    elt: grid,
    target: grid,
    xhr: { status: 500 },
    pathInfo: {
      requestPath: "/compare/grid?date=2026-12-10&step=3&range=day",
      finalRequestPath: "/compare/grid?date=2026-12-10&step=3&range=day",
    },
    requestConfig: { path: "/compare/grid?date=2026-12-10&step=3&range=day" },
    ...(overrides || {}),
  };
}

function reloadButton(grid) {
  return grid.descendants().find((e) => e.classList.contains("comparison-reload-button"));
}

// ---------------------------------------------------------------- 公開 API

test("ブラウザ以外では window に触れずに API を返す", () => {
  const ui = loadComparison();
  assert.equal(typeof ui.install, "function");
  assert.equal(ui.GRID_ID, "comparison-grid");
  assert.equal(ui.DETAIL_ID, "comparison-detail");
  assert.equal(ui.GRID_LOAD_FAILED_MESSAGE, "一覧を読み込めませんでした");
});

test("install は document に 4 つの htmx イベントを登録する", () => {
  const { doc } = install();
  for (const name of ["htmx:responseError", "htmx:sendError", "htmx:beforeSwap", "htmx:beforeRequest"]) {
    assert.equal((doc.listeners[name] || []).length, 1, name);
  }
});

// ---------------------------------------------------------------- 一覧の読み込み失敗（11.4）

test("500 の一覧応答でエラー表示と再読み込みボタンを一覧領域に出す", () => {
  const { doc, grid, htmx } = install();
  doc.dispatch("htmx:responseError", gridErrorDetail(grid));

  const alert = grid.children[0];
  assert.equal(grid.children.length, 1, "前の表示（読み込み中・表）を置き換える");
  assert.ok(alert.classList.contains("comparison-grid-error"));
  assert.equal(alert.getAttribute("role"), "alert");
  assert.ok(alert.textContent.includes("一覧を読み込めませんでした"));
  const button = reloadButton(grid);
  assert.ok(button, "再読み込みボタンがある");
  assert.equal(button.tagName, "BUTTON");
  assert.equal(button.getAttribute("type"), "button");
  assert.equal(button.textContent, "再読み込み");
  assert.equal(button.getAttribute("hx-get"), "/compare/grid?date=2026-12-10&step=3&range=day");
  assert.equal(button.getAttribute("hx-target"), "#comparison-grid");
  assert.equal(button.getAttribute("hx-indicator"), "#comparison-loading");
  assert.equal(button.hasAttribute("hx-push-url"), false, "最初の読み込みは URL を変えない");
  assert.deepEqual(htmx.processed, [alert], "htmx に新しい要素を処理させる");
});

test("通信失敗（sendError）でも同じ表示を出す", () => {
  const { doc, grid } = install();
  const detail = gridErrorDetail(grid);
  delete detail.xhr;
  doc.dispatch("htmx:sendError", detail);
  assert.ok(grid.textContent.includes("一覧を読み込めませんでした"));
  assert.ok(reloadButton(grid));
});

test("再読み込みは最後に失敗した要求の URL を使い、一覧領域の最初の hx-get を使わない", () => {
  const { doc, grid } = install();
  grid.setAttribute("hx-get", "/compare/grid?date=2026-12-10&step=3&range=day");
  grid.setAttribute("hx-vals", '{"notice": "invalid"}');
  // 日付タブ（hx-push-url 付きのリンク）からの要求が失敗した
  const link = el(doc, "a", {
    "hx-get": "/compare/grid?date=2026-12-11&step=3&range=day",
    "hx-push-url": "/compare?date=2026-12-11&step=3&range=day",
  });
  doc.dispatch(
    "htmx:responseError",
    gridErrorDetail(grid, {
      elt: link,
      pathInfo: {
        requestPath: "/compare/grid?date=2026-12-11&step=3&range=day",
        finalRequestPath: "/compare/grid?date=2026-12-11&step=3&range=day",
      },
    })
  );
  const button = reloadButton(grid);
  assert.equal(button.getAttribute("hx-get"), "/compare/grid?date=2026-12-11&step=3&range=day");
  assert.equal(button.getAttribute("hx-push-url"), "/compare?date=2026-12-11&step=3&range=day");
});

test("最初の読み込み（notice=invalid 付き）の失敗はその最終 URL のまま再発行する", () => {
  const { doc, grid } = install();
  doc.dispatch(
    "htmx:responseError",
    gridErrorDetail(grid, {
      pathInfo: {
        requestPath: "/compare/grid?date=2026-12-10&step=3&range=day",
        finalRequestPath: "/compare/grid?date=2026-12-10&step=3&range=day&notice=invalid",
      },
    })
  );
  assert.equal(
    reloadButton(grid).getAttribute("hx-get"),
    "/compare/grid?date=2026-12-10&step=3&range=day&notice=invalid"
  );
});

test("pathInfo がなければ requestConfig.path を使う", () => {
  const ui = loadComparison();
  assert.equal(ui.failedRequestPath({ requestConfig: { path: "/compare/grid?date=x" } }), "/compare/grid?date=x");
  assert.equal(ui.failedRequestPath({ pathInfo: { requestPath: "/a" } }), "/a");
  assert.equal(ui.failedRequestPath({}), null);
});

test("再読み込みボタンからの要求が再び失敗しても、同じ URL のボタンを出し直す", () => {
  const { doc, grid } = install();
  doc.dispatch("htmx:responseError", gridErrorDetail(grid));
  const first = reloadButton(grid);
  doc.dispatch(
    "htmx:sendError",
    gridErrorDetail(grid, {
      elt: first,
      pathInfo: { requestPath: first.getAttribute("hx-get"), finalRequestPath: first.getAttribute("hx-get") },
    })
  );
  const second = reloadButton(grid);
  assert.notEqual(second, first);
  assert.equal(second.getAttribute("hx-get"), first.getAttribute("hx-get"));
});

test("URL が分からないときはエラー文だけを出し、ボタンは出さない", () => {
  const { doc, grid } = install();
  doc.dispatch("htmx:sendError", { elt: grid, target: grid });
  assert.ok(grid.textContent.includes("一覧を読み込めませんでした"));
  assert.equal(reloadButton(grid), undefined);
});

test("一覧領域以外の要求の失敗では一覧を変えない", () => {
  const { doc, grid, detail } = install();
  const before = grid.children.slice();
  doc.dispatch("htmx:responseError", gridErrorDetail(grid, { target: detail, xhr: { status: 404 } }));
  doc.dispatch("htmx:sendError", gridErrorDetail(grid, { target: detail }));
  assert.deepEqual(grid.children, before);
});

// ---------------------------------------------------------------- 詳細のエラー部分 HTML（3.6）

for (const status of [404, 422, 500]) {
  test(`詳細パネルへの ${status} の部分 HTML は差し込み、エラー扱いにしない`, () => {
    const { doc, detail } = install();
    const event = doc.dispatch("htmx:beforeSwap", {
      target: detail,
      xhr: { status },
      shouldSwap: false,
      isError: true,
    });
    assert.equal(event.detail.shouldSwap, true);
    assert.equal(event.detail.isError, false);
  });
}

test("詳細パネルでも想定外の状態コード（502）は既定のまま", () => {
  const { doc, detail } = install();
  const event = doc.dispatch("htmx:beforeSwap", {
    target: detail,
    xhr: { status: 502 },
    shouldSwap: false,
    isError: true,
  });
  assert.equal(event.detail.shouldSwap, false);
  assert.equal(event.detail.isError, true);
});

test("一覧領域への 500 は差し込まない（OOB の差し替えも起こさない）", () => {
  const { doc, grid } = install();
  const event = doc.dispatch("htmx:beforeSwap", {
    target: grid,
    xhr: { status: 500 },
    shouldSwap: false,
    isError: true,
  });
  assert.equal(event.detail.shouldSwap, false);
  assert.equal(event.detail.isError, true);
});

test("成功応答の beforeSwap には手を加えない", () => {
  const { doc, detail } = install();
  const event = doc.dispatch("htmx:beforeSwap", {
    target: detail,
    xhr: { status: 200 },
    shouldSwap: true,
    isError: false,
  });
  assert.equal(event.detail.shouldSwap, true);
  assert.equal(event.detail.isError, false);
});

// ---------------------------------------------------------------- 選択中のセル

test("詳細を開いたセルに選択中の状態を付け、前の選択を外す", () => {
  const { doc, cells } = install();
  const [a, b] = cells;

  doc.dispatch("htmx:beforeRequest", { elt: a.button, target: doc.getElementById("comparison-detail") });
  assert.ok(a.td.classList.contains("is-selected"));
  assert.equal(a.button.getAttribute("aria-pressed"), "true");
  assert.ok(!a.button.classList.contains("is-selected"), "クラスは td に付ける（ボタンの帯は変えない）");

  doc.dispatch("htmx:beforeRequest", { elt: b.button, target: doc.getElementById("comparison-detail") });
  assert.ok(b.td.classList.contains("is-selected"));
  assert.equal(b.button.getAttribute("aria-pressed"), "true");
  assert.ok(!a.td.classList.contains("is-selected"));
  assert.equal(a.button.getAttribute("aria-pressed"), "false");
});

test("セル以外からの要求では選択を変えない", () => {
  const { doc, grid, cells } = install();
  doc.dispatch("htmx:beforeRequest", { elt: cells[0].button });
  const link = el(doc, "a", { class: "control-link" });
  doc.dispatch("htmx:beforeRequest", { elt: link, target: grid });
  doc.dispatch("htmx:beforeRequest", { elt: grid, target: grid });
  assert.ok(cells[0].td.classList.contains("is-selected"));
  assert.equal(cells[0].button.getAttribute("aria-pressed"), "true");
});
