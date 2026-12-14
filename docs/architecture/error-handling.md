# エラー処理の流れ

規約の正本は `.kiro/steering/error-handling.md`。

## 失敗の分類と行き先

```mermaid
flowchart TB
  start(["失敗が起きた"]) --> q1{"想定内か"}
  q1 -->|"入力の誤り"| v["Bean Validation のエラー<br/>→ 422、フォームを再表示<br/>ログなし"]
  q1 -->|"要求の誤り（型が合わない値、UTF-8 として読めない値）"| r["共通ハンドラ<br/>→ 400、共通レイアウトの error/4xx<br/>DEBUG"]
  q1 -->|"業務ルールの違反"| b["業務例外（エラーコード付き）<br/>→ 409 / 422 / 404<br/>DEBUG"]
  q1 -->|"外部ソースの障害"| e["取得状態（FetchResult.Failed）<br/>→ 200 の中で欠け・代替・古いデータとして表示<br/>WARN"]
  q1 -->|"想定外"| u["例外のまま共通ハンドラへ<br/>→ 5xx、一般的なメッセージと要求 ID<br/>ERROR"]
```

## 層ごとの変換

外部ソースの障害は、出力アダプタで値に変わり、例外としては中心に入らない。業務例外は中心で生まれ、入力アダプタで HTTP と日本語のメッセージに変わる。

```mermaid
sequenceDiagram
  participant Web as adapter/in/web
  participant App as application
  participant Dom as domain
  participant Out as adapter/out/external
  participant Ext as 外部 API

  Web->>App: 入力 port を呼ぶ
  App->>Out: 出力 port（fetch）
  Out->>Ext: HTTP（タイムアウト 10 秒、リトライなし）
  Ext-->>Out: 時間切れ / 5xx / 429 / 形式が想定外
  Note over Out: 技術の例外を捕まえて WARN を出す
  Out-->>App: FetchResult.Failed（理由）
  App->>Dom: 取れたデータで採点
  Dom-->>App: 結果（業務ルールの違反なら業務例外）
  App-->>Web: 結果の record（取得状態を含む）
  Note over Web: 業務例外 → ステータスとメッセージ<br/>（messages.properties をエラーコードで引く）
```

## htmx の要求での見せ方

| 状況 | 見せ方 |
|---|---|
| 422 / 409 / 5xx の応答 | `htmx.config.responseHandling` で差し替える設定にし、エラーの部分 HTML を差し替え先に入れる |
| 通信の失敗（応答なし） | 共通のスクリプトで `htmx:sendError` を受け、エラーメッセージと再読み込みの操作を出す |
| 一部の釣り場・ソースだけの失敗 | 画面全体はエラーにせず、その行や項目に欠け・代替・古いデータを示す |

## 関連

- [ADR-0008](../adr/0008-external-failures-as-values.md)、[ADR-0009](../adr/0009-no-retry-in-request.md)
