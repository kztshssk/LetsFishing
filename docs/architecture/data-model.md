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
    fc[("forecast_cache")]
    ttc[("tide_table_cache")]
    ts[("tide_station")]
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

## conditions: 予報・潮位表のキャッシュと観測地点マスタ（`V2__create_conditions_cache.sql`、`V3__create_tide_station.sql`）

3 つの表は `conditions` の永続化アダプタだけが読み書きする。釣り場の表（`spot`）は参照しない。

```mermaid
erDiagram
  forecast_cache {
    varchar_10 kind PK "WEATHER / MARINE"
    numeric_5_2 lat_key PK "0.01 度に丸めた緯度"
    numeric_5_2 lon_key PK "0.01 度に丸めた経度"
    date window_start "保存した 4 日分の初日。任意"
    timestamptz fetched_at "取得時刻。任意"
    text payload "系列の JSON。任意"
    timestamptz last_failed_at "最後の失敗時刻。任意"
    timestamptz retry_not_before "これより前は問い合わせない。任意"
  }
  tide_table_cache {
    varchar_2 station_code PK "地点記号"
    smallint year PK "年"
    varchar_15 status "FOUND / NOT_PUBLISHED / FAILED"
    timestamptz checked_at "取得・確認・失敗の時刻"
    text content "潮位表のテキスト。FOUND のとき"
  }
  tide_station {
    varchar_2 code PK "地点記号"
    varchar_50 name "地点名"
    smallint latitude_deg "緯度の度 0〜90（北緯）"
    smallint latitude_min "緯度の分 0〜59"
    smallint longitude_deg "経度の度 0〜180（東経）"
    smallint longitude_min "経度の分 0〜59"
    smallint source_year "元にした掲載地点一覧表の年版"
  }
```

### `forecast_cache`: 気象・海洋予報のキャッシュ

| 列 | 意味 | 制約 | 補足 |
|---|---|---|---|
| `kind`、`lat_key`、`lon_key` | 予報の種類と、0.01 度に丸めた座標 | 主キー。`kind` は `WEATHER`・`MARINE` の CHECK | 丸めると同じになる近い座標を同じ地点とみなし、外部への問い合わせを減らす（要件 7.1） |
| `window_start` | 保存した 4 日分（今日〜3 日後）の初日 | 任意 | 要求の期間を含むかの判定に使う |
| `fetched_at` | 取得時刻 | 任意 | 保存期間（既定 2 時間）と許容期間（既定 12 時間）の判定に使う。結果の `fetchedAt` になる |
| `payload` | 時間別の系列の JSON | 任意 | 下の「系列の JSON の形が変わったとき」 |
| `last_failed_at`、`retry_not_before` | 最後の失敗時刻と、次に問い合わせてよい時刻 | 任意 | 失敗の直後（既定 5 分、429 の `Retry-After` が長ければそれ）は問い合わせない。失敗だけの行（`payload` なし）もある |

### `tide_table_cache`: 気象庁の潮位表のキャッシュ

| 列 | 意味 | 制約 | 補足 |
|---|---|---|---|
| `station_code`、`year` | 地点記号と年 | 主キー | 潮位表は地点・年ごとに 1 度だけ取得する |
| `status` | 状態 | NOT NULL、`FOUND`・`NOT_PUBLISHED`・`FAILED` の CHECK | `NOT_PUBLISHED` は既定 24 時間、`FAILED` は既定 5 分のあいだ取り直さない |
| `checked_at` | 取得・確認・失敗の時刻 | NOT NULL | |
| `content` | 潮位表のテキスト（固定長 136 文字の行） | 任意 | `FOUND` のときだけ入る。読めない本文は保存結果なしとして取り直す |

### `tide_station`: 潮位観測地点マスタ

| 列 | 意味 | 制約 | 補足 |
|---|---|---|---|
| `code` | 地点記号（2 文字） | 主キー | |
| `name` | 地点名 | NOT NULL | |
| `latitude_deg`、`latitude_min`、`longitude_deg`、`longitude_min` | 緯度・経度の度と分 | NOT NULL、度と分の範囲の CHECK | 一覧表の表記どおり度・分で持ち、度への換算はアダプタで行う |
| `source_year` | 元にした掲載地点一覧表の年版 | NOT NULL | 作り方と翌年の版への更新は [潮位観測地点マスタの運用](../operations/tide-stations.md) |

### 設計上の判断

- **キャッシュの表は失ってよい**: 作り直せるデータなので、復元できなくても外部から取り直せば戻る（deployment の steering）。DB の読み書きに失敗しても要求は失敗させず、読み出しは「保存結果なし」、書き込みは何もしないものとして扱う
- **外部キーを張らない**: `tide_table_cache.station_code` は `tide_station` を参照しない。要求で指定された地点コードは、マスタになくても潮位表を取りにいくため
- **予報を時刻ごとの行にしない**: 予報は 4 日分（96 時刻）をまとめて読み書きするので、系列を JSON の文字列 1 列（`payload`）で持つ
- **系列の JSON の形が変わったとき**: `payload` の JSON は系列の record の項目名のままで、読むときは厳しく確かめる（未知の項目・欠けた項目・型の違いは読めない）。系列の record に項目を足したり名前を変えたりすると、デプロイの前に保存した行は読めず「保存結果なし」になり、次の要求で一度だけ外部から取り直す。マイグレーションは要らないが、デプロイの直後は外部への問い合わせが一時的に増え（キャッシュのある地点数 × 2 種類）、その間に外部が失敗すると古い保存結果での代用（`stale`）もできず値なしになる。ローリング更新で新旧のタスクが並ぶ間は、互いの書いた行を読めずに取り直しが続きうる。それでも厳しくするのは、形の違う JSON を黙って読み替えて、値なしを 0 などと取り違えないため

## 関連

- spec: `.kiro/specs/spot-registry/design.md` の「データモデル」、`research.md` の「設計判断」
- spec: `.kiro/specs/marine-conditions/design.md` の「データモデル」、`research.md` の「設計判断」
- [条件データの形式](conditions-data-format.md)（`conditions` が返す結果の読み方）
- [モジュール構成図](modules.md)
