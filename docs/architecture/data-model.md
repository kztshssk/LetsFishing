# データモデル（ER 図）

規約の正本は `.kiro/steering/architecture.md`（テーブルは担当するモジュールだけが読み書きし、他モジュールのテーブルを参照しない）。テーブルの定義の正本は `src/main/resources/db/migration/` の Flyway のマイグレーション。ここでは、モジュールごとのテーブルと、テーブルどうしの関係を図で示す。

## 全体

テーブルはモジュールごとに分かれ、モジュールをまたぐ外部キーは張らない。モジュールの間で受け渡すのは、公開 API の値（釣り場の識別子や座標など）だけ。

```mermaid
flowchart LR
  subgraph spots["spots（spec: spot-registry）"]
    spot[("spot")]
  end
  subgraph conditions["conditions（spec: marine-conditions）"]
    cond[("予報・潮位表のキャッシュ<br/>（design で決める）")]
  end
  subgraph comparison["comparison（spec: spot-comparison）"]
    cmp[("テーブルを持つかは<br/>design で決める")]
  end

  comparison -. "公開 API で読む<br/>（釣り場の一覧）" .-> spots
  comparison -. "公開 API で読む<br/>（座標を渡して条件を取得）" .-> conditions
```

- 点線は、テーブルの参照ではなく、公開 API を通した読み取りを表す
- `conditions` は釣り場のテーブルを知らない。座標と観測地点コードは `comparison` が引数で渡す（[ADR-0005](../adr/0005-three-domains-one-way-dependency.md)）

## spots: 釣り場（`V1__create_spot.sql`）

```mermaid
erDiagram
  spot {
    uuid id PK "アプリ側で振る UUID"
    varchar_50 name UK "前後の空白を除いた名前"
    double_precision latitude "緯度（度）-90〜90"
    double_precision longitude "経度（度）-180〜180"
    varchar_20 spot_type "BREAKWATER / ROCKY / SURF"
    smallint seaward_bearing_deg "海側の方位 0〜359"
    varchar_1000 memo "任意"
    boolean comparison_target "比較対象。既定は true"
    varchar_2 tide_station_code "潮位観測地点の上書き。任意"
  }
```

| 列 | 意味 | 制約 | 補足 |
|---|---|---|---|
| `id` | 釣り場の識別子 | 主キー | DB の連番ではなく、アプリで UUID を振る。保存の前後でドメインの形が変わらず、将来モジュールを別サービスに分けても困らない |
| `name` | 名前 | NOT NULL、一意（`spot_name_key`） | 重複の確認はアプリでも行う。同時に登録したときの最後の砦が一意制約 |
| `latitude`、`longitude` | 位置 | NOT NULL、地球上の範囲の CHECK | 「日本周辺」（緯度 20〜46、経度 122〜154）は業務ルールなので DB の CHECK には入れない |
| `spot_type` | 種別 | NOT NULL、3つの値の CHECK | 表示は「堤防」「磯」「サーフ」。他機能には `breakwater` などの識別子で渡す |
| `seaward_bearing_deg` | 海側の方位 | NOT NULL、0〜359 の CHECK | 岸から海へ向かう方向。北が 0°、時計回り。風向きとの関係の判定に使う |
| `memo` | メモ | 任意、1000 文字まで | ログには出さない |
| `comparison_target` | 比較対象かどうか | NOT NULL、既定 true | 比較画面に出す釣り場を選ぶ |
| `tide_station_code` | 潮位観測地点コードの上書き | 任意、2 文字 | 英大文字に揃えて保存する。実在するかは確かめない（marine-conditions が扱う） |

### 設計上の判断

- **業務ルールを DB に入れない理由**: 業務ルールの範囲を後で狭めても、保存済みの行が読めなくなったり、マイグレーションが必要になったりしないようにするため。DB の制約は「壊れたデータが入らない」ための構造上の範囲にとどめる。アプリも DB から読むときは構造上の範囲だけを確かめる
- **並び順の索引がない理由**: 一覧の名前順は日本語の照合順でアプリが並べる。DB の照合順序はローカル・テスト・本番で揃うとは限らないので頼らない。件数は数十件の想定
- **作成日時・更新日時の列がない理由**: 要件にないため持たない。必要になったら後方互換のマイグレーションで追加する（[ADR-0016](../adr/0016-flyway-backward-compatible-migration.md)）
- **同時に編集したときは後勝ち**: 版の列（楽観ロック）は持たない。上書きが問題になったら要件を追加して列を足す

## 関連

- spec: `.kiro/specs/spot-registry/design.md` の「データモデル」、`research.md` の「設計判断」
- [モジュール構成図](modules.md)
