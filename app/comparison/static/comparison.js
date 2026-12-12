/*
 * ComparisonScript: 比較画面（/compare）のブラウザ側の補助。page.html の head で htmx の後に読み込む。
 *
 * 1. 一覧の読み込み失敗（11.4）
 *    #comparison-grid を対象とする要求が htmx:responseError（500 の部分 HTML など）または
 *    htmx:sendError（通信断）になったら、一覧領域を「一覧を読み込めませんでした」と
 *    再読み込みボタンに置き換える。
 *    - ボタンは「最後に失敗した要求」の URL（detail.pathInfo.finalRequestPath。GET では hx-vals の
 *      値も含む）を hx-get にする。#comparison-grid 自身の hx-get を再トリガーすると、最初の URL と
 *      notice=invalid で要求してしまうため使わない。失敗した要求の要素に hx-push-url があれば
 *      （切り替えリンク）、それも引き継いで成功時に URL を更新する
 *    - 一覧領域へのエラー応答は htmx の既定どおり swap しない。500 の部分 HTML に含まれる
 *      帯域外更新（切り替え UI・通知欄）も適用せず、枠の切り替え UI は失敗前の選択のままにする
 * 2. 詳細パネルのエラー部分 HTML（3.6）
 *    #comparison-detail を対象とする 404 / 422 / 500 の応答は、サーバーが表示用の部分 HTML
 *    （「釣り場が見つかりません」など）を返すので、htmx:beforeSwap で shouldSwap=true・
 *    isError=false にして差し込む。それ以外の状態コードは既定のまま（差し込まない）
 * 3. 選択中のセル
 *    セルのボタン（.comparison-cell-button）から詳細を要求したら、その td（.comparison-cell）に
 *    is-selected、ボタンに aria-pressed="true" を付け、前に選んだセルからは外す
 *
 * HTML 文字列は組み立てず、DOM API と textContent だけを使う。外部ライブラリは htmx（グローバル）のみ。
 * 公開 API（ブラウザではグローバル `ComparisonUI`、Node では module.exports）は単体テスト用。
 */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComparisonUI = api;
    if (root.document) {
      api.install(root.document, function () {
        return root.htmx;
      });
    }
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var GRID_ID = "comparison-grid";
  var DETAIL_ID = "comparison-detail";
  var LOADING_SELECTOR = "#comparison-loading";
  var GRID_LOAD_FAILED_MESSAGE = "一覧を読み込めませんでした";
  var RELOAD_LABEL = "再読み込み";
  var DETAIL_ERROR_STATUSES = [404, 422, 500];
  var CELL_CLASS = "comparison-cell";
  var CELL_BUTTON_CLASS = "comparison-cell-button";
  var SELECTED_CLASS = "is-selected";

  function targetId(detail) {
    var target = detail && detail.target;
    return target && target.id ? target.id : null;
  }

  /* 失敗した要求の URL。htmx 2 の detail.pathInfo を優先し、なければ requestConfig.path。 */
  function failedRequestPath(detail) {
    var info = (detail && detail.pathInfo) || {};
    var config = (detail && detail.requestConfig) || {};
    return info.finalRequestPath || info.requestPath || config.path || null;
  }

  function pushUrlOf(elt) {
    if (!elt || typeof elt.getAttribute !== "function") {
      return null;
    }
    var value = elt.getAttribute("hx-push-url");
    return value && value !== "false" ? value : null;
  }

  function showGridError(doc, htmx, detail) {
    var grid = detail.target;
    var box = doc.createElement("div");
    box.className = "comparison-grid-error";
    box.setAttribute("role", "alert");
    var message = doc.createElement("p");
    message.textContent = GRID_LOAD_FAILED_MESSAGE;
    box.appendChild(message);

    var path = failedRequestPath(detail);
    if (path) {
      var button = doc.createElement("button");
      button.setAttribute("type", "button");
      button.className = "comparison-reload-button";
      button.setAttribute("hx-get", path);
      button.setAttribute("hx-target", "#" + GRID_ID);
      button.setAttribute("hx-indicator", LOADING_SELECTOR);
      var pushUrl = pushUrlOf(detail.elt);
      if (pushUrl) {
        button.setAttribute("hx-push-url", pushUrl);
      }
      button.textContent = RELOAD_LABEL;
      box.appendChild(button);
    }

    grid.replaceChildren(box);
    if (htmx && typeof htmx.process === "function") {
      htmx.process(box);
    }
    return box;
  }

  /* 詳細パネルの 404 / 422 / 500 の部分 HTML を差し込む。変更したら true。 */
  function allowDetailErrorSwap(detail) {
    if (targetId(detail) !== DETAIL_ID || !detail.xhr) {
      return false;
    }
    if (DETAIL_ERROR_STATUSES.indexOf(detail.xhr.status) === -1) {
      return false;
    }
    detail.shouldSwap = true;
    detail.isError = false;
    return true;
  }

  function selectCell(doc, button) {
    var cell = button.closest("." + CELL_CLASS);
    if (!cell) {
      return null;
    }
    var previous = doc.querySelectorAll("." + CELL_CLASS + "." + SELECTED_CLASS);
    Array.prototype.forEach.call(previous, function (td) {
      td.classList.remove(SELECTED_CLASS);
      var prevButton = td.querySelector("." + CELL_BUTTON_CLASS);
      if (prevButton) {
        prevButton.setAttribute("aria-pressed", "false");
      }
    });
    cell.classList.add(SELECTED_CLASS);
    button.setAttribute("aria-pressed", "true");
    return cell;
  }

  function isCellButton(elt) {
    return !!(elt && elt.classList && elt.classList.contains(CELL_BUTTON_CLASS));
  }

  function install(doc, getHtmx) {
    function onGridError(event) {
      var detail = event.detail;
      if (targetId(detail) === GRID_ID) {
        showGridError(doc, getHtmx(), detail);
      }
    }
    doc.addEventListener("htmx:responseError", onGridError);
    doc.addEventListener("htmx:sendError", onGridError);
    doc.addEventListener("htmx:beforeSwap", function (event) {
      allowDetailErrorSwap(event.detail);
    });
    doc.addEventListener("htmx:beforeRequest", function (event) {
      var elt = event.detail && event.detail.elt;
      if (isCellButton(elt)) {
        selectCell(doc, elt);
      }
    });
  }

  return {
    GRID_ID: GRID_ID,
    DETAIL_ID: DETAIL_ID,
    GRID_LOAD_FAILED_MESSAGE: GRID_LOAD_FAILED_MESSAGE,
    RELOAD_LABEL: RELOAD_LABEL,
    DETAIL_ERROR_STATUSES: DETAIL_ERROR_STATUSES,
    failedRequestPath: failedRequestPath,
    showGridError: showGridError,
    allowDetailErrorSwap: allowDetailErrorSwap,
    selectCell: selectCell,
    install: install,
  };
});
