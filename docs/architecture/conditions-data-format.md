# 条件データの形式

`conditions` モジュールが返す条件データ（`MarineConditions`）の読み方。下流の機能（spot-comparison の比較画面と採点）は、この文書と公開 API の型だけを頼りにし、`conditions` の内部の実装に依存しない。

- 形式の正本はコードの公開 API（`com.letsfishing.conditions` パッケージ直下の record と列挙）。設計は `.kiro/specs/marine-conditions/design.md`（「conditions の公開 API」）、調べた根拠は `.kiro/specs/marine-conditions/research.md` にある
- この文書に公開 API の型の名前、record の項目名、列挙の値がすべて載っていることは、単体テスト（`ConditionsDataFormatDocumentTest`）が確かめる。型や項目を変えるときは、この文書も同じ変更で直す

## 形式の版

- 結果の `schemaVersion` は形式の版で、今は `"1"`（定数 `MarineConditions.SCHEMA_VERSION`）
- 版を上げるのは、形・単位・値なしの表し方を変えるとき。下流の採点と表示に影響するので、spot-comparison の spec も見直す
- 結果は Java の不変の `record` と変更できない `List` で受け渡す。JSON などに直列化して外に出す形式は定めていない

## 共通の約束

- **時刻**: 日時は `ZonedDateTime`（`Asia/Tokyo`）、日付は `LocalDate`（`Asia/Tokyo` の暦日）
- **単位**: 数値の項目は名前の末尾で単位を示す（下の表）。方位は度で表す
- **値なし**: 値がない項目は `null` で表す（`@Nullable` の付いた項目だけ）。0 や番兵値（潮位表の空き枠の `9999`、`999` など）で代用しない。満干のリストは、値がなければ空のリストにする
- **件数**: `hourly` は「期間の日数 × 24」件、`daily` は「期間の日数」件。外部ソースがすべて失敗しても件数は変わらず、値が `null` になる

| 名前の末尾 | 単位 | 例 |
|---|---|---|
| `Ms` | m/s | `windSpeedMs` |
| `Deg` | 度 | `windDirectionDeg` |
| `Mm` | mm | `precipitationMm` |
| `M` | m | `waveHeightM` |
| `S` | 秒 | `wavePeriodS` |
| `Cm` | cm | `tideCm` |
| `Km` | km | `distanceKm` |
| `Days` | 日 | `moonAgeDays` |

## 要求（`ConditionsQuery`）

結果の `query` には、要求の内容がそのまま入る。

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `location` | `Coordinates`（`core`） | なし | 指定座標。`latitude`・`longitude`（度）。緯度 20〜46、経度 122〜154（両端を含む） |
| `startDate` | `LocalDate` | なし | 開始日。今日（`Asia/Tokyo`）以降 |
| `endDate` | `LocalDate` | なし | 終了日。開始日以降、今日から 3 日後まで |
| `tideStationCode` | `String` | 指定がない | 潮位観測地点コード（英大文字・数字 2 文字） |

要求が誤っていれば、結果の代わりに `InvalidConditionsQueryException` が投げられる（コードは `conditions.out-of-window`、`conditions.invalid-period`、`conditions.out-of-area`、`conditions.invalid-station-code`）。外部ソースの障害では例外を投げず、取得状態で知らせる。

## 結果（`MarineConditions`）

| 項目 | 型 | 意味 |
|---|---|---|
| `schemaVersion` | `String` | 形式の版（`"1"`） |
| `query` | `ConditionsQuery` | 要求の内容 |
| `hourly` | `List<HourlyConditions>` | 期間内の各日 0〜23 時の値。時刻の昇順 |
| `daily` | `List<DailyConditions>` | 期間内の各日の値。日付の昇順 |
| `statuses` | `SourceStatuses` | 気象・波・潮汐の取得状態 |
| `waveGrid` | `WaveGrid` | 波の値の格子点 |
| `tide` | `TideInfo` | 潮汐の情報（ソース、基準面、観測地点） |
| `attributions` | `List<Attribution>` | この結果の作成に使ったソースの出典 |

### 時間別（`HourlyConditions`）

`time` 以外はすべて値なし（`null`）になりうる。系列にない時刻や、外部ソースが値を返さなかった時刻は `null`。

| 項目 | 型 | 単位 | 意味 | ソース |
|---|---|---|---|---|
| `time` | `ZonedDateTime` | — | 時刻（毎正時） | — |
| `windSpeedMs` | `Double` | m/s | 風速（地上 10 m） | Open-Meteo の気象予報 |
| `windDirectionDeg` | `Double` | 度 | 風向。風が吹いてくる方位 | 同上 |
| `windGustMs` | `Double` | m/s | 直前 1 時間の最大瞬間風速（地上 10 m） | 同上 |
| `precipitationMm` | `Double` | mm | 直前 1 時間の降水量の合計（雨・にわか雨・雪を含む） | 同上 |
| `weatherCode` | `Integer` | — | 天気（WMO 天気コード。降水の天気は直前 1 時間を表す） | 同上 |
| `waveHeightM` | `Double` | m | 有義波高 | Open-Meteo の海洋予報 |
| `waveDirectionDeg` | `Double` | 度 | 平均波向（波が来る方位） | 同上 |
| `wavePeriodS` | `Double` | 秒 | 波の周期 | 同上 |
| `swellWaveHeightM` | `Double` | m | うねりの波高 | 同上 |
| `swellWaveDirectionDeg` | `Double` | 度 | うねりの平均波向（うねりが来る方位） | 同上 |
| `swellWavePeriodS` | `Double` | 秒 | うねりの周期 | 同上 |
| `tideCm` | `Double` | cm | 潮位。基準面は `tide.datum`（下の「潮位の基準面」） | `tide.source` のソース |

### 日別（`DailyConditions`）

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `date` | `LocalDate` | なし | 日付 |
| `highTides` | `List<TideEvent>` | 空のリスト | 満潮。最大 4 回、時刻の昇順 |
| `lowTides` | `List<TideEvent>` | 空のリスト | 干潮。最大 4 回、時刻の昇順 |
| `tideEventsEstimated` | `boolean` | なし | 満干が代替の潮位の極大・極小から推定したものなら true |
| `sunrise` | `ZonedDateTime` | 算出できない日 | 指定座標の日の出 |
| `sunset` | `ZonedDateTime` | 算出できない日 | 指定座標の日の入り |
| `moonAgeDays` | `double` | なし | その日の正午（`Asia/Tokyo`）の月齢（日） |
| `tidePhase` | `TidePhase` | なし | 潮回り（下の「潮回り」） |

- `TideEvent` は満干の 1 回で、`time`（時刻）と `tideCm`（潮位、cm。基準面は `tide.datum`）を持つ
- 日の出・日の入り、月齢、潮回りは commons-suncalc で計算する。外部ソースを使わないので、取得の成否にかかわらず値が入る

### 波の格子点（`WaveGrid`）

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `gridPoint` | `Coordinates` | 海洋予報がない | 海洋予報が実際に値を返した格子点 |
| `distanceKm` | `Double` | 海洋予報がない | 指定座標から格子点までの大圏距離（km） |
| `farFromLocation` | `boolean` | なし | 距離が警告距離（設定値 `wave-grid-warning-distance-km`、既定 5 km）以上なら true |

`farFromLocation` が true のとき、波の値は釣り場の目の前ではなく沖合の状況を表す。表示や採点では、その旨を示すか重みを下げる。

### 潮汐の情報（`TideInfo`）

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `source` | `TideSource` | なし | 潮位のソース |
| `datum` | `TideDatum` | ソースが `NONE` | 潮位の基準面 |
| `station` | `TideStationRef` | 観測地点がない | 選んだ（指定された）観測地点 |
| `selection` | `StationSelection` | なし | 観測地点の選ばれ方 |
| `fallbackReason` | `SourceProblem` | 気象庁の潮位を使えた | 気象庁の潮位を使えなかった理由 |

観測地点（`TideStationRef`）:

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `code` | `String` | なし | 地点記号（2 文字） |
| `name` | `String` | 観測地点マスタにない指定コード | 地点名 |
| `location` | `Coordinates` | 同上 | 観測地点の緯度・経度（度） |
| `distanceKm` | `Double` | 同上 | 指定座標から観測地点までの大圏距離（km） |

`TideSource`（潮位のソース）:

| 値 | 意味 | `datum` | `tideEventsEstimated` |
|---|---|---|---|
| `JMA_TIDE_TABLE` | 気象庁の潮位表。期間内の全日の毎時潮位がそろうときだけ使う | `TIDE_TABLE_DATUM` | false |
| `OPEN_METEO_SEA_LEVEL` | Open-Meteo の海洋予報の海面高度（代替） | `MEAN_SEA_LEVEL` | true |
| `NONE` | 潮位なし。`tideCm` はすべて `null`、満干は空 | `null` | false |

`StationSelection`（観測地点の選ばれ方）:

| 値 | 意味 |
|---|---|
| `SPECIFIED` | 要求の `tideStationCode` で指定された地点。観測地点マスタになくても、その地点の潮位表を取りにいく |
| `NEAREST` | 指定座標の最寄りの地点（上限距離は設定値 `station-max-distance-km`、既定 50 km） |
| `NONE` | 地点なし（上限距離の内に地点がない、または観測地点マスタを読めない） |

### 出典（`Attribution`）

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `source` | `String` | なし | ソース名（`Open-Meteo`、`気象庁`） |
| `text` | `String` | なし | 表示する出典の文 |
| `link` | `URI` | なし | 出典のリンク |
| `license` | `String` | ライセンスがない | ライセンス名（`CC BY 4.0`、`政府標準利用規約 2.0`） |

`attributions` には、この結果の作成に実際に使ったソースの出典だけが入る（気象か波が `OK`、または潮位が代替なら Open-Meteo、潮位が気象庁なら気象庁）。使い得るすべてのソースの出典は `MarineConditionsUseCase.attributions()` で別に得られる。

## 潮位の基準面

1 つの結果の中で、`tideCm`（毎時と満干）はすべて `tide.source` の 1 つのソースから作る。気象庁の潮位と代替の潮位を混ぜない。

| `TideDatum` | ソース | 値の作り方 | 注意 |
|---|---|---|---|
| `TIDE_TABLE_DATUM` | 気象庁の潮位表 | 潮位表の毎時潮位と満干（cm、整数） | 潮位表基準面からの高さ。平均海面ではない。満干の時刻は分まで |
| `MEAN_SEA_LEVEL` | Open-Meteo の `sea_level_height_msl` | m の値を 100 倍し、0.1 cm に丸める（`0.29` m は `29.0` cm。浮動小数点の端数を残さない） | 平均海面からの高さで、負の値もある。潮汐のほか気圧などの効果も含む予報値。満干は毎時の値の極大・極小から推定するので、時刻は毎正時 |

- 基準面が違うので、2 つのソースの値は比べられない。グラフや採点では `tide.datum` を見て扱いを分け、別のソースの値を同じ軸に並べない
- 気象庁の潮位を使うのは、期間内の全日について観測地点の潮位表がそろうときだけ。1 日でも欠ければ期間全体を代替にする（日によってソースが変わることはない）
- 代替の満干は、期間の前後 1 日の値も含めて推定する（期間の初日 0 時台や最終日 23 時台の満干を落とさないため）。推定の満干は 1 日 4 回までで、超えたら遅い時刻を除く

## 取得状態（`SourceStatuses`、`SourceStatus`）

`statuses` は、ソースごとの `SourceStatus` を `weather`（気象）、`waves`（波）、`tide`（潮汐）に持つ。

| 項目 | 型 | 値なし | 意味 |
|---|---|---|---|
| `state` | `SourceState` | なし | 正常・欠損・代替 |
| `fetchedAt` | `ZonedDateTime` | 使ったデータがない | 使ったデータを外部から取得した時刻 |
| `stale` | `boolean` | なし | 保存期間切れの古いデータを使ったなら true |
| `problem` | `SourceProblem` | 問題がない | 欠損・代替・古いデータの理由 |

`SourceState`:

| 値 | 意味 | `fetchedAt` | `problem` |
|---|---|---|---|
| `OK` | 値を取得できた。保存期間内の保存結果、新しく取得した結果、許容期間内の古い保存結果（`stale` が true）のどれか | あり | `stale` が true なら古いデータを使った理由、そうでなければ `null` |
| `MISSING` | 値を取得できなかった。そのソースの項目は `null` | `null` | 理由 |
| `FALLBACK` | 本来のソースの代わりに代替のソースを使った（潮汐だけ。気象庁の代わりに海洋予報の海面高度） | 代替に使った海洋予報の取得時刻 | 気象庁の潮位を使えなかった理由（`tide.fallbackReason` と同じ） |

- **古いデータ（`stale`）**: 気象・波の予報の再取得に失敗し、保存期間（既定 2 時間）は過ぎたが許容期間（既定 12 時間）内の保存結果があれば、それを使って `stale` を true にする。保存結果に含まれない日の時刻は `null` になる。`fetchedAt` で何時間前のデータかを示せる
- 潮汐が `OK`（気象庁）のとき、`fetchedAt` は使った年の潮位表のうち最も古い取得時刻で、`stale` は常に false。潮汐が `FALLBACK` のとき、`fetchedAt` と `stale` は海洋予報のもの
- 潮汐が `MISSING`（気象庁の潮位も代替もない）のとき、`problem` は気象庁の潮位を使えなかった理由

`SourceProblem`（理由）:

| 値 | 分類 | 意味 |
|---|---|---|
| `TIMEOUT` | 外部の障害 | 時間切れ（設定値 `http-timeout`、既定 10 秒） |
| `RATE_LIMITED` | 外部の障害 | 利用上限による拒否（HTTP 429） |
| `UPSTREAM_ERROR` | 外部の障害 | 5xx や接続の失敗など。潮汐では観測地点マスタを読めない場合も含む |
| `MALFORMED_RESPONSE` | 外部の障害 | 応答が想定した形式でない。不正な値は結果に入れない |
| `BACKING_OFF` | 問い合わせを控えた | 失敗の直後（既定 5 分）なので問い合わせなかった |
| `NO_STATION_NEARBY` | 潮位表を使えない | 上限距離の内に観測地点がない |
| `NOT_PUBLISHED` | 潮位表を使えない | その年の潮位表にその地点が掲載されていない |
| `INCOMPLETE_TABLE` | 潮位表を使えない | 潮位表に期間の一部の日しかない |

- 気象・波の `problem` は外部の障害か `BACKING_OFF`。潮汐の `problem` は 8 つのどれにもなりうる
- 外部ソースがすべて使えなくても結果は返る。日の出・日の入り、月齢、潮回りは入り、3 つの取得状態が `MISSING` になる

## 潮回り

日ごとの値（`DailyConditions`）の `moonAgeDays`（月齢）と `tidePhase`（潮回り）の決め方。

### 月齢

- その日の正午（Asia/Tokyo）の時点で、直前の朔（新月）から経過した日数（小数）
- 朔の時刻は commons-suncalc の月の位相の計算で求める。外部ソースを使わないので、取得の成否にかかわらず値が入る
- 朔の時刻が正午より後の日は、ひとつ前の朔から数えるので 29 台になる。翌日の正午には 0〜1 になる

### 月齢と潮回りの対応表

月齢を整数に切り捨て、次の表で潮回りを引く。29 以上は大潮とする（朔望月は最長で約 29.8 日）。

| 月齢（切り捨て） | 潮回り |
|---|---|
| 0, 1, 2 | 大潮 |
| 3, 4, 5, 6 | 中潮 |
| 7, 8, 9 | 小潮 |
| 10 | 長潮 |
| 11 | 若潮 |
| 12, 13 | 中潮 |
| 14, 15, 16, 17 | 大潮 |
| 18, 19, 20, 21 | 中潮 |
| 22, 23, 24 | 小潮 |
| 25 | 長潮 |
| 26 | 若潮 |
| 27, 28 | 中潮 |
| 29 | 大潮 |

- 気象庁や国立天文台は、潮回りの名前と月齢の公式な対応表を定めていない。この表は日本の潮見表で一般に使われる対応を採った（[国立天文台 暦Wiki「大潮・小潮」](https://eco.mtk.nao.ac.jp/koyomi/wiki/C4ACBCAE2FC2E7C4ACBEAEC4AC.html)）
- 潮回りの英語の定数は `TidePhase` の `OOSHIO`（大潮）、`NAKASHIO`（中潮）、`KOSHIO`（小潮）、`NAGASHIO`（長潮）、`WAKASHIO`（若潮）
- 表の正本はコードの `TidePhaseTable`（`conditions/domain/`）。この節の表と一致することを単体テスト（`TidePhaseTableTest`）が文書を読んで確かめるので、表を変えるときはコードと文書を同じ変更で直す。spot-comparison の採点も見直す
