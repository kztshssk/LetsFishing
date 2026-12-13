/*
 * htmx の共通設定。共通レイアウトの <head> で htmx の直後に読み込む（steering の error-handling.md「画面への出し方」）。
 *
 * - 応答の扱い: 204 は差し替えない。2xx・404・409・422 は差し替える。5xx はエラーとして差し替える。その他はエラーとして差し替えない
 * - 通信の失敗（応答なし）: 要求の差し替え先に、エラーの部分 HTML と同じ見た目のメッセージと再読み込みの操作を出す
 * - エラーの部分 HTML の「再読み込み」（data-core-reload）で画面を読み込み直す
 */
(function () {
    "use strict";

    htmx.config.responseHandling = [
        { code: "204", swap: false },
        { code: "2..", swap: true },
        { code: "404", swap: true },
        { code: "409", swap: true },
        { code: "422", swap: true },
        { code: "5..", swap: true, error: true },
        { code: "...", swap: false, error: true }
    ];

    // 雛形は共通レイアウトの <template id="core-send-error">（fragments/error-panel と同じ部品）
    document.addEventListener("htmx:sendError", function (event) {
        var target = event.detail.target || event.detail.elt;
        var template = document.getElementById("core-send-error");
        if (!target || !template) {
            return;
        }
        target.replaceChildren(template.content.cloneNode(true));
    });

    document.addEventListener("click", function (event) {
        if (event.target instanceof Element && event.target.closest("[data-core-reload]")) {
            window.location.reload();
        }
    });
})();
