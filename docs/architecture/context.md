# システムコンテキスト図

LetsFishing を 1 つの箱として見たときの、利用者と外部システムとの関係。

```mermaid
flowchart LR
  user["利用者<br/>自分と少人数の釣り仲間<br/>（PC のブラウザ）"]
  app["LetsFishing<br/>釣り場の登録・条件の集約・比較"]
  om["Open-Meteo<br/>天気・風・波の予報"]
  jma["気象庁<br/>潮位表"]
  osm["OpenStreetMap<br/>地図タイル"]

  user -->|"HTTPS（認証なし）"| app
  app -->|"予報の取得<br/>1〜3 時間キャッシュ"| om
  app -->|"潮位表の取得<br/>年単位でキャッシュ"| jma
  user -->|"地図タイルの取得<br/>（ブラウザから直接）"| osm
```

## 要素

| 要素 | 役割 | 制約 |
|---|---|---|
| 利用者 | 1〜3 日先の釣行に向けて、候補釣り場を比べて行き先と時間帯を決める | 信頼できる少人数。認証なし（[ADR-0015](../adr/0015-no-authentication.md)） |
| LetsFishing | 釣り場の登録・共有、外部データの取得とキャッシュ、比較と参考スコア | 日本沿岸のみ。時刻は Asia/Tokyo |
| Open-Meteo | 時間別・日別の天気、風、波。潮位のフォールバック | 非商用のみ。約 10,000 回/日、600 回/分。CC BY 4.0 の出典表示 |
| 気象庁 潮位表 | 潮位の主ソース（潮位表基準面、cm） | CORS 非対応のためサーバー側で取得する。政府標準利用規約 2.0 の出典表示 |
| OpenStreetMap | 地図の表示（Leaflet） | 通常の閲覧のみ。一括の先読みとオフライン保存はしない。出典表示 |

- 日の出・日の入りは外部から取得せず、アプリの中で計算する（ライブラリは marine-conditions の design で選ぶ）
- 対象外: 釣果の記録・収集、釣り場の自動列挙、スマホ向けの最適化、4 日以上先の予報、通知

## 関連

- [ADR-0002](../adr/0002-server-side-rendering.md)、[ADR-0006](../adr/0006-server-side-fetch-and-db-cache.md)、[ADR-0007](../adr/0007-tide-source-separation.md)
