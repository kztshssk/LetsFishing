# 技術設計書: marine-conditions

## 概要

**目的**: marine-conditions は、座標と 1〜3 日先までの期間を受け取り、風・波・天気・潮汐・日の出入り・潮回りを、単位と欠損の扱いをそろえた時間別・日別の条件データとして返す。外部への負荷を抑えるため取得結果を DB に保存して再利用し、外部ソースの障害時も、欠けているソースと代替値の有無を示したうえで、取れた範囲の結果を返す。

**利用者**: 呼び出し元は下流の機能（spot-comparison）で、公開 API の入力 port（`MarineConditionsUseCase`）を通して条件データを受け取る。運用者は設定値（保存期間など）と潮位観測地点マスタを管理する。

**影響**: `conditions` モジュールと、その保存領域（予報のキャッシュ、潮位表のキャッシュ、観測地点マスタの 3 つの表）を新しく作る。spot-registry が用意した `core` の共有の値（`Coordinates`、`BusinessException`、`AppTime`、`Clock`）を使い、`core` と `spots` は変更しない。画面は持たない。

### 目標
- 要件 1〜10 のとおりに、条件データを 1 つの結果として返す
- 外部ソースの障害時も、要求全体を失敗させずに取得状態を返す（要件 8）
- 外部への問い合わせを、地点ごと・保存期間ごとに最小限にする（要件 7）
- 下流が内部実装に依存しない、版付きの結果形式を提供する（要件 10）

### 対象外
- 画面と表示用のラベル（天気コードの日本語化など）。spot-comparison が担当する
- 釣り場の登録・保存、比較と採点
- 4 日以上先の予報、気象警報・注意報、釣果データ
- 観測地点マスタの更新画面（運用者は SQL で更新する）
- キャッシュの古い行の掃除

## 境界の約束

### この spec が持つもの
- **`conditions` モジュール**: 外部ソースからの取得と正規化、キャッシュ、観測地点マスタ、潮位表の解析、日の出・日の入りと潮回りの算出、結果の組み立て
- **公開 API**: `MarineConditionsUseCase`、受け渡し用の `ConditionsQuery`、`MarineConditions` とそれを構成する `record`・列挙、`InvalidConditionsQueryException`。他のモジュールには名前付きインターフェース `conditions::query` で渡す（`@NamedInterface("query")`。名前なしのインターフェースも公開されたまま残る）
- **保存領域**: `forecast_cache`、`tide_table_cache`、`tide_station` の 3 つの表とマイグレーション（V2、V3）
- **設定**: `letsfishing.conditions.*`（保存期間、許容期間、警告距離、選択上限距離、控える期間、時間切れ、接続先 URL）
- **人向けの文書**: 条件データの形式と潮回りの対応表（`docs/architecture/conditions-data-format.md`）

### 対象外
- 釣り場の登録情報の参照（座標と地点コードは引数で受け取るだけ。要件 1.7）
- 出典フッターの描画（spot-registry の共通レイアウトが常に出す）。本機能は出典の情報を結果に含めるだけ
- 条件データの表示と採点（spot-comparison）
- `core` と `spots` の変更

### 許可する依存
- `conditions` → `core`（`@ApplicationModule(allowedDependencies = "core")`）。`spots` には依存しない
- `conditions` の `domain` と `application` → 公開 API、`core` の素の値、JDK（`java.time`、`java.util.concurrent` を含む）、commons-suncalc（天文計算）、SLF4J、JSpecify、`jakarta.transaction.Transactional`、jMolecules の注釈
- `conditions` のアダプタ → Spring（`RestClient`）、JPA、Jackson
- 外部: Open-Meteo の気象予報（`api.open-meteo.com`）、海洋予報（`marine-api.open-meteo.com`）、気象庁の潮位表（`www.data.jma.go.jp`）

### 再検証が必要になる変更
- `MarineConditions` とそれを構成する型の形、`schemaVersion`、単位、値なしの表し方を変えるとき — spot-comparison（結果形式の版を上げる）
- `SourceStatus`・`SourceProblem`・`TideSource`・`TideDatum` の値を増減するとき — spot-comparison の表示
- 出典の情報（`Attribution`）を変えるとき — spot-comparison と、spot-registry の共通フッターの文言
- 潮回りの対応表を変えるとき — `docs/architecture/conditions-data-format.md` と spot-comparison の採点
- 設定キーや既定値を変えるとき — deployment（本番の環境変数）
- 外部のホスト名を増やすとき — deployment（Fargate のタスクの外向き通信）
- 1 回の画面表示で `get` を多数（釣り場の数だけ）呼ぶとき — spot-comparison（1 件あたり DB 接続を同時に最大 3 使う。釣り場の数が多ければ呼び出しの並行数を絞る）

## アーキテクチャ

### アーキテクチャの方式と境界

```mermaid
graph TB
    Caller[spot-comparison]

    subgraph conditions
        UseCase[MarineConditionsUseCase]
        subgraph application
            Service[MarineConditionsService]
            ForecastSrc[CachedForecastSource]
            TideSrc[TideTableSource]
            Ports[Output ports]
        end
        subgraph domain
            Rules[ConditionsQueryRule]
            Parser[TideTableParser]
            Astro[SunMoonCalculator and TidePhaseTable]
            Assembler[ConditionsAssembler]
        end
        subgraph adapter_out_external
            Weather[OpenMeteoWeatherClient]
            Marine[OpenMeteoMarineClient]
            Jma[JmaTideTableClient]
        end
        subgraph adapter_out_persistence
            Cache[ForecastCacheAdapter and TideTableCacheAdapter]
            Stations[TideStationAdapter]
        end
    end

    OpenMeteo[Open-Meteo APIs]
    JmaSite[JMA tide tables]
    DB[(PostgreSQL)]

    Caller --> UseCase
    Service -.-> UseCase
    Service --> Rules
    Service --> ForecastSrc
    Service --> TideSrc
    Service --> Assembler
    Assembler --> Astro
    ForecastSrc --> Ports
    TideSrc --> Ports
    TideSrc --> Parser
    Weather -.-> Ports
    Marine -.-> Ports
    Jma -.-> Ports
    Cache -.-> Ports
    Stations -.-> Ports
    Weather --> OpenMeteo
    Marine --> OpenMeteo
    Jma --> JmaSite
    Cache --> DB
    Stations --> DB
```

- **方式**: 機能モジュール × ヘキサゴナル（architecture.md）。点線は「実装する」
- **依存の向き**（左にあるものだけに依存してよい）: `core の値` → `conditions の公開 API` → `domain` → `application` → `adapter`（out） → `config`
- **外部の障害は値で返す**（ADR-0008、error-handling.md）: 外部 API の出力アダプタは例外を投げず、`FetchResult`（取得できた／できなかった＋理由）を返す
- **DB のトランザクションの外で取得する**: キャッシュの読み書きはアダプタの短いトランザクションで行い、外部 API の呼び出しはトランザクションの外で行う

### 技術スタック

| 層 | 採用するもの / 版 | この機能での役割 | 備考 |
|---|---|---|---|
| サーバー | Java 25、Spring Boot 4.1.x、Spring Modulith 2.1.x | ユースケース、モジュールの境界 | spot-registry と同じ |
| 外部 API | Spring の `RestClient`（JDK の `HttpClient`） | 3 つの外部ソースの取得 | 接続と読み取りの時間切れを設定する |
| 天文計算 | commons-suncalc 3.11 | 日の出・日の入り、月の位相（朔の時刻） | 新しい依存（tech.md に追記する） |
| データ | PostgreSQL 17、Spring Data JPA、Flyway | キャッシュと観測地点マスタ | 予報の系列は JSON の文字列で保存する |
| テスト | JUnit、AssertJ、`MockRestServiceServer`、Testcontainers | 単体、外部 API のアダプタ、永続化 | テストからネットワークに出ない |

選定の理由は `research.md` を参照する。

## ファイル構成の計画

Java のパスは `src/main/java/com/letsfishing/` からの相対で示す。

### ディレクトリ構成

```
conditions/
├── package-info.java                  # @ApplicationModule(allowedDependencies = "core")
├── MarineConditionsUseCase.java       # 入力 port（@PrimaryPort）: get(query)、attributions()
├── ConditionsQuery.java               # 要求（座標、開始日、終了日、地点コード）
├── MarineConditions.java              # 結果（版、要求、時間別、日別、取得状態、格子点、潮汐の情報、出典）
├── HourlyConditions.java              # 1 時間ごとの値（気象・波・潮位）
├── DailyConditions.java               # 1 日ごとの値（満潮・干潮、日の出入り、月齢、潮回り）
├── TideEvent.java                     # 満潮・干潮の 1 回（時刻、潮位 cm）
├── TidePhase.java                     # 潮回りの列挙（大潮・中潮・小潮・長潮・若潮）
├── SourceStatuses.java                # 気象・波・潮汐の取得状態
├── SourceStatus.java                  # 1 ソースの取得状態（状態、取得時刻、古いか、問題）
├── SourceState.java                   # OK / MISSING / FALLBACK
├── SourceProblem.java                 # 欠損・代替の理由の列挙
├── WaveGrid.java                      # 波の格子点（座標、距離 km、遠方の警告）
├── TideInfo.java                      # 潮位のソース、基準面、観測地点、選ばれ方、代替の理由
├── TideSource.java                    # JMA_TIDE_TABLE / OPEN_METEO_SEA_LEVEL / NONE
├── TideDatum.java                     # TIDE_TABLE_DATUM / MEAN_SEA_LEVEL
├── TideStationRef.java                # 観測地点（コード、名称、座標、距離 km）
├── StationSelection.java              # SPECIFIED / NEAREST / NONE
├── Attribution.java                   # 出典（ソース名、表示文、リンク、ライセンス）
├── InvalidConditionsQueryException.java # 業務例外（エラーコードは下の表）
├── domain/
│   ├── ConditionsQueryRule.java       # 要求の検証（期間、順序、対象範囲、地点コードの形式）
│   ├── ForecastWindow.java            # 取得する 4 日分（今日〜3 日後）
│   ├── ForecastKey.java               # 保存のキー（0.01 度に丸めた座標）
│   ├── ForecastKind.java              # WEATHER / MARINE
│   ├── WeatherSeries.java             # 気象の時間別の系列（取得した 4 日分）
│   ├── MarineSeries.java              # 波と海面高度の時間別の系列と格子点
│   ├── TideTableParser.java           # 気象庁の潮位表（固定長）の解析
│   ├── TideTableYear.java             # 1 地点・1 年分の解析結果（日ごとの毎時潮位と満干）
│   ├── TideExtremaEstimator.java      # 毎時潮位の極大・極小から満干を推定（フォールバック用）
│   ├── GeoDistance.java               # 2 点間の大圏距離（km）
│   ├── NearestStationSelector.java    # 最寄りの観測地点の選択（上限距離つき）
│   ├── TideStation.java               # 観測地点マスタの 1 件
│   ├── SunMoonCalculator.java         # 日の出・日の入り、月齢（commons-suncalc）
│   ├── TidePhaseTable.java            # 月齢と潮回りの対応表
│   ├── ConditionsAssembler.java       # 系列・潮汐を MarineConditions に組み立てる（天文の値もここで求める）
│   ├── SourcedSeries.java             # 系列と取得状態の組（domain は application に依存できないので domain に置く）
│   ├── TideTableResult.java           # 潮汐の材料（地点、選ばれ方、年ごとの解析結果、使えない理由、取得時刻）
│   └── SourceAttributions.java        # 出典の定数（Open-Meteo、気象庁）
├── application/
│   ├── MarineConditionsService.java   # 入力 port の実装。並行取得と組み立て
│   ├── CachedForecastSource.java      # 予報の取得の方針（保存期間、控える期間、許容期間）
│   ├── TideTableSource.java           # 潮位表の取得の方針（年ごとに 1 回、掲載なしの記録）
│   ├── FetchResult.java               # 取得できた / できなかった（sealed interface）
│   ├── CachedForecast.java            # 保存した予報（系列、初日、取得時刻、失敗の記録）
│   ├── CachedTideTable.java           # 保存した潮位表（本文・掲載なし・失敗と時刻）
│   ├── ConditionsSettings.java        # ユースケースが使う設定値（record）
│   ├── WeatherForecastFetcher.java    # 出力 port: 気象予報の取得
│   ├── MarineForecastFetcher.java     # 出力 port: 海洋予報の取得
│   ├── TideTableFetcher.java          # 出力 port: 潮位表のテキストの取得
│   ├── ForecastCache.java             # 出力 port: 予報の保存と読み出し、失敗の記録
│   ├── TideTableCache.java            # 出力 port: 潮位表の保存と読み出し、掲載なしと失敗の記録
│   └── TideStationRepository.java     # 出力 port: 観測地点マスタ
├── adapter/
│   └── out/
│       ├── external/
│       │   ├── package-info.java      # @SecondaryAdapter
│       │   ├── OpenMeteoWeatherClient.java  # WeatherForecastFetcher の実装
│       │   ├── OpenMeteoMarineClient.java   # MarineForecastFetcher の実装
│       │   ├── OpenMeteoResponses.java      # 応答の JSON を受ける record
│       │   ├── JmaTideTableClient.java      # TideTableFetcher の実装
│       │   ├── ExternalCall.java            # 1 回の GET、計時、FetchResult への変換、ログを 1 回（想定内のステータスを値にする expectedStatus を差し込める）
│       │   ├── OpenMeteoParsing.java        # Open-Meteo の応答の検証（必須の項目、配列の長さ、時刻）と座標の文字列化
│       │   └── ExternalFailures.java        # 技術の例外と HTTP ステータスを SourceProblem に変える
│       └── persistence/
│           ├── package-info.java      # @SecondaryAdapter
│           ├── PersistenceFailures.java     # DB の失敗のログの詳細（例外の型の名前だけ）
│           ├── ForecastCacheJpaEntity.java / ForecastCacheJpaRepository.java / ForecastCacheAdapter.java
│           ├── TideTableCacheJpaEntity.java / TideTableCacheJpaRepository.java / TideTableCacheAdapter.java
│           ├── TideStationJpaEntity.java / TideStationJpaRepository.java / TideStationAdapter.java
│           └── SeriesJson.java        # WeatherSeries / MarineSeries と JSON の文字列の変換（Jackson）
└── config/
    ├── ConditionsConfig.java          # ユースケースの Bean、RestClient（時間切れ）、設定の受け渡し
    └── ConditionsProperties.java      # @ConfigurationProperties("letsfishing.conditions")、起動時に検証

src/main/resources/db/migration/
├── V2__create_conditions_cache.sql    # forecast_cache、tide_table_cache
└── V3__create_tide_station.sql        # tide_station と、2026 年版の掲載地点の初期データ（一覧表の度・分をそのまま写す）

src/test/java/com/letsfishing/conditions/
├── domain/        # 各ドメインの部品の単体テスト
├── application/   # MarineConditionsServiceTest、CachedForecastSourceTest、TideTableSourceTest（出力 port のフェイク）
├── adapter/out/   # 外部 API（MockRestServiceServer）、永続化（Testcontainers）
├── config/        # ConditionsPropertiesTest（起動時の検証）、ConditionsRestClientTest（時間切れの実測）
├── ConditionsApplicationIntegrationTest.java  # アプリ全体の起動（外部 API はループバックの HTTP サーバー）
└── ConditionsDataFormatDocumentTest.java      # 公開 API の型・項目・列挙値が形式の文書に現れる
src/test/resources/conditions/        # 実データの断片のフィクスチャ（Open-Meteo の JSON、潮位表のテキスト）

docs/architecture/conditions-data-format.md  # 人向け: 条件データの形式、単位、値なし、潮回りの対応表
docs/operations/tide-stations.md             # 人向け: 観測地点マスタの作り方と年版の更新の手順（SQL の例つき）
```

### 変更するファイル
- `build.gradle.kts` — commons-suncalc を `implementation` に追加する
- `src/main/resources/application.yml` — `letsfishing.conditions.*` の既定値を足す（画面を持たないので文言のファイルは足さない）
- `docs/architecture/data-model.md` — ER 図に conditions の 3 つの表を足す
- `docs/architecture/generated/` — `./gradlew architectureDocs` で生成し直す（ADR-0018）
- `.kiro/steering/tech.md` — 天文計算のライブラリ（commons-suncalc）を記す

## システムの流れ

### 条件データの要求

```mermaid
sequenceDiagram
    participant C as 呼び出し元
    participant S as MarineConditionsService
    participant R as ConditionsQueryRule
    participant F as CachedForecastSource
    participant T as TideTableSource
    participant A as ConditionsAssembler

    C->>S: get(query)
    S->>R: validate(query, today)
    alt 要求が不正
        R-->>C: InvalidConditionsQueryException
    end
    par 気象
        S->>F: weatherSource.get(window, from, to)
    and 海洋
        S->>F: marineSource.get(window, from, to)
    and 潮位表
        S->>T: get(location, stationCode, from, to)
    end
    S->>A: assemble(query, weather, marine, tide)
    A-->>C: MarineConditions
```

- 3 つの取得は仮想スレッドで並行に行い、どれかが失敗しても他を待って結果を組み立てる（要件 8.2）
- `window` は Service が今日から作る取得の 4 日分（`ForecastWindow.startingOn(location, today)`）。`from`・`to` は要求の期間
- 日の出・日の入りと月齢は外部ソースに依存しない計算なので、`ConditionsAssembler` の中で求め、取得の成否にかかわらず結果に入る（要件 6.5、8.4）

### 予報の取得の方針（CachedForecastSource）

```mermaid
flowchart TB
    Start[要求] --> Fresh{保存期間内の保存結果がある}
    Fresh -->|はい| UseFresh[保存結果を使う OK]
    Fresh -->|いいえ| Backoff{失敗の直後で控える期間内}
    Backoff -->|はい| Stale
    Backoff -->|いいえ| Fetch[外部から取得]
    Fetch -->|成功| Save[保存して使う OK]
    Fetch -->|失敗| Record[失敗時刻を記録]
    Record --> Stale{許容期間内の保存結果がある}
    Stale -->|はい| UseStale[古い保存結果を使う OK 古い]
    Stale -->|いいえ| Missing[値なし MISSING]
```

- 「保存結果がある」は、保存した 4 日分が要求の期間をすべて含む場合に限る（`ForecastWindow.covers(from, to)` で判定する）。前日に保存した 4 日分でも、保存期間内で要求の期間を含めば使う。日付が変わって要求の最終日を含まなくなれば取り直しになる
- 許容期間内の古い保存結果が要求の期間の一部しか含まない（前日に保存した 4 日分など）ときは、含まれる日の値だけを使い、残りの時刻は値なしにする。要求の期間と 1 日も重ならなければ `MISSING`
- 古い保存結果を使うとき（控える期間内、または取得の失敗の後）は、保存期間内の保存結果でも常に `OK`・`stale = true`
- 各期間は「今 < 基準の時刻 + 期間」で判定し、ちょうど期間に達した時点で期間切れとする
- 保存期間（既定 2 時間、1〜3 時間）、許容期間（既定 12 時間）、控える期間（既定 5 分）は設定値（要件 7.2、7.6）

### 潮汐の決め方

```mermaid
flowchart TB
    Start[潮汐] --> Spec{地点コードの指定がある}
    Spec -->|はい| UseSpec[指定の地点 SPECIFIED]
    Spec -->|いいえ| Near{50 km 以内に観測地点がある}
    Near -->|はい| UseNear[最寄りの地点 NEAREST]
    Near -->|いいえ| Fallback
    UseSpec --> Jma{期間内の全日が潮位表から得られる}
    UseNear --> Jma
    Jma -->|はい| Official[気象庁の潮位 潮位表基準面]
    Jma -->|いいえ| Fallback{海洋予報の海面高度がある}
    Fallback -->|はい| Alt[代替の潮位 平均海面 満干は推定]
    Fallback -->|いいえ| None[潮位と満干は値なし MISSING]
```

- 気象庁の潮位を使うのは、期間内の全日がそろうときだけ。一部の日だけそろう場合も代替にし、1 つの結果の中で混ぜない（要件 5.3）
- 期間が年をまたぐときは、2 年分の潮位表を使う（1 つの取得の中で年ごとに順に取得する）

## 要件のトレーサビリティ

| 要件 | 概要 | コンポーネント | インターフェース | 流れ |
|---|---|---|---|---|
| 1.1 | 時間別と日別を 1 つの結果で | MarineConditionsService、ConditionsAssembler | `get(ConditionsQuery)` → `MarineConditions` | 条件データの要求 |
| 1.2 | Asia/Tokyo の暦日とタイムゾーン付きの時刻 | ConditionsAssembler、AppTime | `ZonedDateTime`、`LocalDate` | – |
| 1.3 | 今日〜3 日後の範囲外を拒否 | ConditionsQueryRule | `conditions.out-of-window` | 条件データの要求 |
| 1.4 | 開始日 > 終了日を拒否 | ConditionsQueryRule | `conditions.invalid-period` | 条件データの要求 |
| 1.5 | 日本周辺の範囲外を拒否 | ConditionsQueryRule | `conditions.out-of-area` | 条件データの要求 |
| 1.6 | 地点コードの形式 | ConditionsQueryRule | `conditions.invalid-station-code` | 条件データの要求 |
| 1.7 | 釣り場を参照しない | ConditionsQuery、許可する依存 | `spots` への依存なし（Modulith） | – |
| 2.1 | 風・降水・天気の各時刻の値 | OpenMeteoWeatherClient、HourlyConditions | `windSpeedMs` など | – |
| 2.2 | 1 回の呼び出しにまとめる | OpenMeteoWeatherClient | `hourly` に全変数を指定 | – |
| 2.3 | 値なしを 0 や番兵値で代用しない | WeatherSeries、HourlyConditions | `@Nullable Double` | – |
| 3.1 | 波・うねりの各時刻の値 | OpenMeteoMarineClient、HourlyConditions | `waveHeightM` など | – |
| 3.2 | 格子点の座標と距離 | OpenMeteoMarineClient、GeoDistance、WaveGrid | `WaveGrid.gridPoint`、`distanceKm` | – |
| 3.3 | 遠方の格子点の警告 | ConditionsAssembler、ConditionsSettings | `WaveGrid.farFromLocation` | – |
| 3.4 | 波の値なし | MarineSeries、HourlyConditions | `@Nullable Double` | – |
| 4.1 | 指定の地点を使う | TideTableSource、TideInfo | `StationSelection.SPECIFIED` | 潮汐の決め方 |
| 4.2 | 最寄りの地点を自動で選ぶ | NearestStationSelector、TideStationRef | `StationSelection.NEAREST` | 潮汐の決め方 |
| 4.3 | 選択上限距離より遠いなら使わない | NearestStationSelector | `stationMaxDistanceKm` | 潮汐の決め方 |
| 4.4 | 毎時潮位と満干（最大 4 回） | TideTableParser、DailyConditions | `tideCm`、`highTides`、`lowTides` | 潮汐の決め方 |
| 4.5 | 潮位表基準面の明示 | TideInfo | `TideDatum.TIDE_TABLE_DATUM` | – |
| 4.6 | 空き枠を含めない | TideTableParser | 空き枠の除外 | – |
| 4.7 | 観測地点マスタを更新できる形で持つ | TideStationAdapter、`tide_station` 表 | `TideStationRepository` | – |
| 5.1 | 気象庁が得られないときの代替の潮位 | ConditionsAssembler、MarineSeries | `TideSource.OPEN_METEO_SEA_LEVEL` | 潮汐の決め方 |
| 5.2 | 代替であること・基準面・理由の明示 | TideInfo、SourceStatus | `TideDatum.MEAN_SEA_LEVEL`、`fallbackReason` | – |
| 5.3 | 混在させない | ConditionsAssembler | 全日がそろうときだけ気象庁 | 潮汐の決め方 |
| 5.4 | 代替のときの満干の推定 | TideExtremaEstimator | `tideEventsEstimated` | – |
| 5.5 | どちらもないときは値なし | ConditionsAssembler | `SourceState.MISSING` | 潮汐の決め方 |
| 6.1 | 日の出・日の入り | SunMoonCalculator | `sunrise`、`sunset` | – |
| 6.2 | 正午の月齢と潮回り | SunMoonCalculator、TidePhaseTable | `moonAge`、`TidePhase` | – |
| 6.3 | 対応表の公開と一致 | TidePhaseTable、conditions-data-format.md | – | – |
| 6.4 | 算出できない日は値なし | SunMoonCalculator | `@Nullable ZonedDateTime` | – |
| 6.5 | 外部に依存しない | SunMoonCalculator | 取得の成否と無関係 | 条件データの要求 |
| 7.1 | 保存期間内は保存結果から応答 | CachedForecastSource、ForecastWindow | 0.01 度の丸め | 予報の取得の方針 |
| 7.2 | 保存期間の設定（1〜3 時間、既定 2 時間） | ConditionsProperties | `forecast-ttl` | – |
| 7.3 | 期間切れは取り直す | CachedForecastSource | – | 予報の取得の方針 |
| 7.4 | 潮位表は地点・年ごとに 1 回 | TideTableSource、TideTableCache | – | – |
| 7.5 | 掲載なしの記録（既定 24 時間） | TideTableSource、TideTableCache | `tide-not-found-ttl` | – |
| 7.6 | 許容期間内の古い保存結果 | CachedForecastSource | `stale-allowance`、`stale=true` | 予報の取得の方針 |
| 7.7 | 再起動後も再利用 | ForecastCacheAdapter、TideTableCacheAdapter | PostgreSQL | – |
| 8.1 | ソースごとの取得状態 | SourceStatuses、SourceStatus | `state`、`fetchedAt`、`stale` | – |
| 8.2 | 失敗しても全体を失敗させない | MarineConditionsService、FetchResult | `Failed(reason)` | 条件データの要求 |
| 8.3 | 10 秒で打ち切る | ConditionsConfig、ExternalFailures | `http-timeout`、`TIMEOUT` | – |
| 8.4 | 全ソースが使えないときも算出値を返す | ConditionsAssembler | 全ソース MISSING | 条件データの要求 |
| 8.5 | 想定外の形式は欠損 | 各外部クライアント | `MALFORMED_RESPONSE` | – |
| 9.1 | 使ったソースの出典 | ConditionsAssembler、SourceAttributions | `attributions` | – |
| 9.2 | Open-Meteo の出典 | SourceAttributions | – | – |
| 9.3 | 気象庁の出典 | SourceAttributions | – | – |
| 9.4 | すべての出典の一覧 | MarineConditionsUseCase | `attributions()` | – |
| 10.1 | 形式の文書化と版 | MarineConditions、conditions-data-format.md | `schemaVersion = "1"` | – |
| 10.2 | 単位を含む項目名と値なし | 公開 API の record | `windSpeedMs`、`tideCm` など | – |
| 10.3 | 要求の内容を含める | MarineConditions | `query` | – |
| 10.4 | 外部ソースの差し替え | 出力 port、ConditionsProperties | 接続先 URL の設定、テストのフェイク | – |

## コンポーネントとインターフェース

| コンポーネント | 層 | 役割 | 要件 | 主な依存 | 契約 |
|---|---|---|---|---|---|
| MarineConditionsUseCase / MarineConditionsService | 公開 API / application | 要求の受け付け、並行取得、組み立て | 1.1〜1.7、8.2、8.4、9.4 | 出力 port (P0)、Clock (P0) | Service |
| ConditionsQueryRule | domain | 要求の検証 | 1.3〜1.6 | – | Service |
| CachedForecastSource | application | 予報の保存と再利用、控える、古い結果 | 7.1〜7.3、7.6、8.1 | ForecastCache (P0)、各 Fetcher (P0) | Service |
| TideTableSource | application | 潮位表の取得と保存、掲載なしの記録 | 4.1〜4.4、7.4、7.5 | TideTableCache (P0)、TideTableFetcher (P0)、TideStationRepository (P0) | Service |
| 外部 API のクライアント | adapter/out/external | 取得と変換、失敗の分類 | 2.1〜2.3、3.1、3.2、8.3、8.5 | Open-Meteo (P1)、気象庁 (P1) | Service |
| 永続化アダプタ | adapter/out/persistence | キャッシュと観測地点マスタ | 4.7、7.4、7.5、7.7 | PostgreSQL (P0) | Service、Batch |
| TideTableParser / TideExtremaEstimator | domain | 潮位表の解析、満干の推定 | 4.4、4.6、5.4 | – | Service |
| SunMoonCalculator / TidePhaseTable | domain | 日の出入り、月齢、潮回り | 6.1〜6.5 | commons-suncalc (P1) | Service |
| ConditionsAssembler | domain | 結果の組み立て、潮汐の決定、出典 | 1.1、1.2、3.3、5.1〜5.5、8.1、8.4、9.1〜9.3 | – | Service |

### conditions の公開 API

#### MarineConditionsUseCase

| 項目 | 内容 |
|---|---|
| 役割 | 呼び出し元に条件データと出典の一覧を提供する |
| 要件 | 1.1〜1.7、8.2、8.4、9.4、10.1〜10.3 |

**責務と制約**
- 要求の検証に通らなければ `InvalidConditionsQueryException` を投げる。外部ソースの障害では例外を投げない
- 結果は不変の `record` と変更できない `List` で返す

**契約**: Service [x] / API [ ] / Event [ ] / Batch [ ] / State [ ]

##### サービスのインターフェース
```java
package com.letsfishing.conditions;

@PrimaryPort
public interface MarineConditionsUseCase {
    /** @throws InvalidConditionsQueryException 期間・座標・地点コードが不正 */
    MarineConditions get(ConditionsQuery query);

    /** 本機能が使い得るすべてのソースの出典（要件 9.4）。 */
    List<Attribution> attributions();
}

public record ConditionsQuery(
        Coordinates location,              // core の値
        LocalDate startDate,               // Asia/Tokyo の暦日
        LocalDate endDate,
        @Nullable String tideStationCode)  // 英大文字・数字 2 文字。指定がなければ null
{}

public record MarineConditions(
        String schemaVersion,              // "1"
        ConditionsQuery query,             // 要求の内容（要件 10.3）
        List<HourlyConditions> hourly,     // 期間内の各日 0〜23 時、時刻の昇順
        List<DailyConditions> daily,       // 期間内の各日、日付の昇順
        SourceStatuses statuses,
        WaveGrid waveGrid,
        TideInfo tide,
        List<Attribution> attributions)    // この結果の作成に使ったソースの出典
{}

public record HourlyConditions(
        ZonedDateTime time,                // Asia/Tokyo
        @Nullable Double windSpeedMs,
        @Nullable Double windDirectionDeg, // 風が吹いてくる方位
        @Nullable Double windGustMs,
        @Nullable Double precipitationMm,
        @Nullable Integer weatherCode,     // WMO 天気コード
        @Nullable Double waveHeightM,      // 有義波高
        @Nullable Double waveDirectionDeg,
        @Nullable Double wavePeriodS,
        @Nullable Double swellWaveHeightM,
        @Nullable Double swellWaveDirectionDeg,
        @Nullable Double swellWavePeriodS,
        @Nullable Double tideCm)           // 基準面は TideInfo.datum
{}

public record DailyConditions(
        LocalDate date,
        List<TideEvent> highTides,         // 最大 4 回、時刻の昇順。潮汐が欠損なら空
        List<TideEvent> lowTides,
        boolean tideEventsEstimated,       // 代替の潮位の極値から推定したなら true
        @Nullable ZonedDateTime sunrise,
        @Nullable ZonedDateTime sunset,
        double moonAgeDays,                // その日の正午（Asia/Tokyo）の月齢
        TidePhase tidePhase)
{}

public record TideEvent(ZonedDateTime time, double tideCm) {}

public enum TidePhase {
    OOSHIO("大潮"), NAKASHIO("中潮"), KOSHIO("小潮"), NAGASHIO("長潮"), WAKASHIO("若潮");
    public String label();
}

public record SourceStatuses(SourceStatus weather, SourceStatus waves, SourceStatus tide) {}

public record SourceStatus(
        SourceState state,                 // OK / MISSING / FALLBACK
        @Nullable ZonedDateTime fetchedAt, // 使ったデータの取得時刻
        boolean stale,                     // 保存期間切れの古いデータなら true
        @Nullable SourceProblem problem)   // MISSING・FALLBACK・stale の理由
{}

public enum SourceProblem {
    TIMEOUT, RATE_LIMITED, UPSTREAM_ERROR, MALFORMED_RESPONSE,  // 外部の障害
    BACKING_OFF,                                                  // 失敗の直後で問い合わせを控えた
    NO_STATION_NEARBY, NOT_PUBLISHED, INCOMPLETE_TABLE            // 潮位表を使えない理由
}

public record WaveGrid(
        @Nullable Coordinates gridPoint,   // 海洋予報が実際に値を返した格子点
        @Nullable Double distanceKm,       // 指定座標からの大圏距離
        boolean farFromLocation)           // 警告距離以上なら true（値は沖合の状況）
{}

public record TideInfo(
        TideSource source,                 // JMA_TIDE_TABLE / OPEN_METEO_SEA_LEVEL / NONE
        @Nullable TideDatum datum,         // TIDE_TABLE_DATUM / MEAN_SEA_LEVEL。NONE なら null
        @Nullable TideStationRef station,  // 選んだ（指定された）観測地点
        StationSelection selection,        // SPECIFIED / NEAREST / NONE
        @Nullable SourceProblem fallbackReason) // 気象庁の潮位を使えなかった理由
{}

public record TideStationRef(
        String code,
        @Nullable String name,             // マスタにない指定コードなら null
        @Nullable Coordinates location,
        @Nullable Double distanceKm) {}

public record Attribution(String source, String text, URI link, @Nullable String license) {}

public final class InvalidConditionsQueryException extends BusinessException {
    public InvalidConditionsQueryException(String code, String detail);
}
```

**業務例外のエラーコード**

| コード | 要件 | 条件 |
|---|---|---|
| `conditions.out-of-window` | 1.3 | 期間が今日（Asia/Tokyo）より前、または今日から 3 日後より先の日を含む |
| `conditions.invalid-period` | 1.4 | 開始日が終了日より後 |
| `conditions.out-of-area` | 1.5 | 緯度 20〜46、経度 122〜154（両端を含む）の外 |
| `conditions.invalid-station-code` | 1.6 | 地点コードが `^[A-Z0-9]{2}$` に合わない |

- 事前条件: なし（検証は本機能が行う）
- 事後条件: `hourly` は「期間の日数 × 24」件、`daily` は「期間の日数」件。値がない項目は `null`
- 不変条件: 1 つの結果の中で、`tideCm` と満干はすべて同じソース（`TideInfo.source`）から作る

### conditions の domain

#### ConditionsQueryRule

| 項目 | 内容 |
|---|---|
| 役割 | 要求を検証し、違反を業務例外にする |
| 要件 | 1.3、1.4、1.5、1.6 |

- `validate(ConditionsQuery query, LocalDate today)`。`today` はユースケースが `Clock`（Asia/Tokyo）から求めて渡す
- 検査の順序: 期間の順序（1.4） → 期間の範囲（1.3） → 座標（1.5） → 地点コード（1.6）。最初の違反で例外にする
- 日本周辺の範囲は spots の `SpotConstraints` を参照せず、本モジュールの定数として持つ（`spots` に依存しないため。値は同じ）

#### TideTableParser と TideExtremaEstimator

| 項目 | 内容 |
|---|---|
| 役割 | 潮位表の固定長テキストを日ごとの値にする。代替の潮位から満干を推定する |
| 要件 | 4.4、4.6、5.4 |

- `TideTableParser.parse(String text, String stationCode) → TideTableYear`
  - 各行を列の位置で切り出す（空白で分割しない）: 毎時潮位 `[0,72)` を 3 文字ずつ 24 個、年月日 `[72,78)`、地点記号 `[78,80)`、満潮 `[80,108)`・干潮 `[108,136)` を 7 文字（時刻 4 ＋潮位 3）ずつ 4 組
  - 満干の時刻が `9999` または潮位が `999` の組は空き枠として除く（4.6）。毎時潮位に `999` があれば、その日を不完全とする
  - 行が 136 文字でない、数値でない、地点記号が違う、などは形式の誤りとして `IllegalArgumentException`（呼び出し側が `MALFORMED_RESPONSE` にする）
- `TideExtremaEstimator.estimate(LocalDate firstDate, List<@Nullable Double> hourlyTideCm) → Extrema(highs, lows)`: `firstDate` の 0 時から始まる毎時の系列を受け取り、前後の時刻より高い（低い）時刻を極大（極小）とする。平らな区間は最初の時刻を採る。系列の両端と、前後に値なしがある時刻は極値にしない。1 日最大 4 回で、超えたら遅い時刻を除く。日の境目の満干を落とさないよう、呼び出し側は期間全体の系列を 1 回で渡す

#### SunMoonCalculator と TidePhaseTable

| 項目 | 内容 |
|---|---|
| 役割 | 日の出・日の入り、月齢、潮回りを外部ソースに依存せずに求める |
| 要件 | 6.1〜6.5 |

- `sunTimes(Coordinates, LocalDate) → (sunrise, sunset)`: commons-suncalc の `SunTimes` で、その日の 0 時（Asia/Tokyo）から 24 時間の範囲で探す。見つからなければ `null`（6.4）
- `moonAgeDays(LocalDate) → double`: その日の正午（Asia/Tokyo）の直前の朔からの経過日数
- `TidePhaseTable.of(double moonAgeDays) → TidePhase`: 月齢を整数に切り捨て、research.md の対応表で引く（29 以上は大潮）。表は `docs/architecture/conditions-data-format.md` にも同じものを載せる（6.3）

#### ConditionsAssembler

| 項目 | 内容 |
|---|---|
| 役割 | 取得した系列・潮位表・天文の値から、要求の期間の結果を組み立てる |
| 要件 | 1.1、1.2、3.2、3.3、5.1〜5.5、8.1、8.4、9.1〜9.3 |

- `new ConditionsAssembler(waveGridWarningDistanceKm)`、`assemble(ConditionsQuery, SourcedSeries<WeatherSeries>, SourcedSeries<MarineSeries>, TideTableResult) → MarineConditions`
- 時刻の軸は、期間内の各日の 0〜23 時（Asia/Tokyo）。系列にない時刻の値は `null`
- 日の出・日の入り、月齢、潮回りは `SunMoonCalculator` と `TidePhaseTable` でここで求める（Service は求めない）
- 潮汐の決定は「潮汐の決め方」のとおり。代替の潮位は `sea_level_height_msl`（m）× 100 を cm にし、0.1 cm に丸める。代替の満干の推定には、系列にあれば期間の前後 1 日も含めて渡し、期間内の日だけに振り分ける
- 代替（`FALLBACK`）のときの取得時刻と `stale` は海洋予報の取得状態から取り、問題の欄は潮位表を使えなかった理由にする。理由がなければ、地点がないときは `NO_STATION_NEARBY`、地点があるのに全日そろわないときは `INCOMPLETE_TABLE`
- 出典: 気象か波が `OK` なら Open-Meteo、潮汐が `FALLBACK` でも Open-Meteo、潮汐が気象庁なら気象庁を含める
- 波の格子点の距離が警告距離以上なら `farFromLocation = true`（3.3）

### conditions の application

#### MarineConditionsService

| 項目 | 内容 |
|---|---|
| 役割 | 入力 port の実装。検証、並行取得、組み立て |
| 要件 | 1.1、1.7、8.2、8.4、9.4 |

**責務と制約**
- `new MarineConditionsService(CachedForecastSource<WeatherSeries>, CachedForecastSource<MarineSeries>, TideTableSource, ConditionsSettings, Clock)`
- `Clock` から今日（Asia/Tokyo）を 1 回だけ求め、`ConditionsQueryRule` で検証する。天文の値は求めない（`ConditionsAssembler` が求める）
- 気象・海洋・潮位表の取得を、要求ごとに作る仮想スレッドの `ExecutorService` で並行に行い、`try-with-resources` で閉じる
- トランザクションを持たない（キャッシュの読み書きはアダプタの中で短く完結する）
- 取得の方針が投げた想定外の例外（バグ）は欠損にせず、そのまま上げる（ERROR は共通のハンドラで 1 回出す）
- 呼び出し元のログの文脈（MDC の `requestId`）を取得の仮想スレッドに引き継ぐ（取得のスレッドで出る WARN にも同じ ID を付けるため）
- 待ち時間の上限は持たず、外部 API のクライアントの時間切れ（1 回の呼び出しにつき `http-timeout`）に任せる
- **DB 接続の使い方**: 並行に動く3つの取得は、それぞれ「キャッシュの読み出し（短いトランザクション）→ 外部の呼び出し（接続を持たない）→ 書き込み（短いトランザクション）」の順で進む。外部の呼び出しの間は DB の接続を持たないので、1 件の要求が同時に使う接続は最大 3 で、使う時間はミリ秒単位に限られる。接続プールの大きさ（Hikari の既定 10）は変えない
- Spring の注釈を付けず、`config` で `@Bean` として生成する

#### CachedForecastSource

| 項目 | 内容 |
|---|---|
| 役割 | 予報の取得の方針（保存期間、控える期間、許容期間）を、気象と海洋で共通に扱う |
| 要件 | 7.1、7.2、7.3、7.6、8.1、8.2 |

```java
package com.letsfishing.conditions.application;

/** T は WeatherSeries か MarineSeries。ForecastCache が種類ごとに find・save を持つので、種類ごとのファクトリで作る。 */
public final class CachedForecastSource<T> {
    public static CachedForecastSource<WeatherSeries> weather(
            WeatherForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock);
    public static CachedForecastSource<MarineSeries> marine(
            MarineForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock);

    /** window（取得する 4 日分）の保存結果か取得結果のうち、要求の期間 from〜to をまかなえる系列と取得状態を返す。値がなければ series は null。 */
    public SourcedSeries<T> get(ForecastWindow window, LocalDate from, LocalDate to);
}

// domain に置く（ConditionsAssembler の入力のため）
public record SourcedSeries<T>(@Nullable T series, SourceStatus status) {}

public sealed interface FetchResult<T> {
    record Fetched<T>(T value, ZonedDateTime fetchedAt) implements FetchResult<T> {}
    record Failed<T>(SourceProblem reason, @Nullable Duration retryAfter) implements FetchResult<T> {}
}
```

- 方針は「予報の取得の方針」の図のとおり。`fetchedAt` は保存結果の取得時刻、`stale` は古い保存結果で代用したとき `true`（保存期間切れのとき、または期間の一部しか含まない保存結果を使ったとき）
- 失敗の後に次に問い合わせてよい時刻は「今 + max(控える期間, 429 の `Retry-After`)」
- ログは出さない（外部の失敗の WARN はクライアントで 1 回出す）

#### TideTableSource

| 項目 | 内容 |
|---|---|
| 役割 | 観測地点を決め、必要な年の潮位表を保存結果か外部から得る |
| 要件 | 4.1、4.2、4.3、4.4、7.4、7.5 |

- `new TideTableSource(TideTableFetcher, TideTableCache, TideStationRepository, ConditionsSettings, Clock)`、`get(Coordinates location, @Nullable String stationCode, LocalDate from, LocalDate to) → TideTableResult`
- 地点の決定: 指定があればそれ（マスタにあれば `TideStation.toRef` で名称・座標・距離も付ける。マスタにない・読めないときは地点記号だけで使う）。なければ `NearestStationSelector`（上限 50 km、ちょうどを含む、同じ距離なら地点記号の昇順）。上限内に地点がなければ `NO_STATION_NEARBY`、マスタを読めなければ `UPSTREAM_ERROR`
- 年ごと: 保存済みならそれを使う。掲載なしの記録が 24 時間以内なら問い合わせない（`NOT_PUBLISHED`）。失敗の直後で控える期間内なら問い合わせない（`BACKING_OFF`。潮位表の 429 の `Retry-After` は使わない）
- 取得した 404 は掲載なしとして記録する。その他の失敗は失敗時刻を記録する
- 解析の失敗と、要求と違う年の本文は `MALFORMED_RESPONSE` として失敗を記録し、本文は保存しない。この誤りは外部 API のクライアントでは見つけられないので、ここで WARN を 1 回出す。保存済みの本文が読めなければ WARN を出して取り直す
- 戻り値は `TideTableResult`（地点の情報、選ばれ方、解析した年ごとの `TideTableYear`、使えない理由、取得時刻）。取得時刻は使えた年の中で最も古い時刻、理由は最初に得られなかった年のもの。片方の年が得られなくても、得られた年は含める

#### 出力 port

```java
package com.letsfishing.conditions.application;

@SecondaryPort
public interface WeatherForecastFetcher {
    FetchResult<WeatherSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate);
}

@SecondaryPort
public interface MarineForecastFetcher {
    /** 波・うねりと海面高度（sea_level_height_msl）を 1 回でまとめて取る。格子点の座標を含む。 */
    FetchResult<MarineSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate);
}

@SecondaryPort
public interface TideTableFetcher {
    TideTableFetch fetch(String stationCode, int year);

    sealed interface TideTableFetch {
        record Found(String text, ZonedDateTime fetchedAt) implements TideTableFetch {}
        record NotPublished() implements TideTableFetch {}            // 404
        record Failed(SourceProblem reason) implements TideTableFetch {}
    }
}

@SecondaryPort
public interface ForecastCache {
    Optional<CachedForecast<WeatherSeries>> findWeather(ForecastKey key);
    Optional<CachedForecast<MarineSeries>> findMarine(ForecastKey key);
    void saveWeather(ForecastKey key, WeatherSeries series, LocalDate windowStart, ZonedDateTime fetchedAt);
    void saveMarine(ForecastKey key, MarineSeries series, LocalDate windowStart, ZonedDateTime fetchedAt);
    void recordFailure(ForecastKind kind, ForecastKey key, ZonedDateTime failedAt, @Nullable ZonedDateTime retryNotBefore);
}

@SecondaryPort
public interface TideTableCache {
    Optional<CachedTideTable> find(String stationCode, int year);  // 本文・掲載なし・失敗の記録
    void saveFound(String stationCode, int year, String text, ZonedDateTime fetchedAt);
    void saveNotPublished(String stationCode, int year, ZonedDateTime checkedAt);
    void recordFailure(String stationCode, int year, ZonedDateTime failedAt);
}

@SecondaryPort
public interface TideStationRepository {
    /** DB の失敗なら空の Optional。マスタが空なら Optional.of(List.of())。 */
    Optional<List<TideStation>> findAll();
    /** マスタにない場合も DB の失敗の場合も空（指定の地点はどちらでも地点記号だけで使うため区別しない）。 */
    Optional<TideStation> findByCode(String code);
}
```

### conditions のアダプタ

#### 外部 API のクライアント

| 項目 | 内容 |
|---|---|
| 役割 | 外部 API を呼び、応答をドメインの系列に変える。失敗は例外にせず理由に変える |
| 要件 | 2.1、2.2、2.3、3.1、3.2、3.4、8.3、8.5 |

| クライアント | 要求 | 取り出すもの |
|---|---|---|
| OpenMeteoWeatherClient | `GET {weather-base-url}/v1/forecast?latitude&longitude&hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code&wind_speed_unit=ms&timezone=Asia/Tokyo&start_date&end_date` | 時刻ごとの値（`null` はそのまま値なし） |
| OpenMeteoMarineClient | `GET {marine-base-url}/v1/marine?latitude&longitude&hourly=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,swell_wave_period,sea_level_height_msl&timezone=Asia/Tokyo&start_date&end_date` | 時刻ごとの値と、応答の `latitude`・`longitude`（格子点） |
| JmaTideTableClient | `GET {jma-base-url}/kaiyou/data/db/tide/suisan/txt/{year}/{code}.txt` | テキスト（200）、掲載なし（404） |

- 失敗の分類（`ExternalFailures`）: 時間切れ → `TIMEOUT`、429 → `RATE_LIMITED`（`Retry-After` があれば渡す）、その他の 4xx・5xx・接続の失敗 → `UPSTREAM_ERROR`、JSON の解析の失敗・必須の項目がない・配列の長さが合わない・時刻が読めない・格子点の座標がないか範囲外・本文が空 → `MALFORMED_RESPONSE`（8.5）
- 本文の受け取りの途中で時間切れになると IOException になるので、要求の開始から `http-timeout` 以上たってからの失敗も `TIMEOUT` にする
- 海洋予報の全時刻が値なしの応答は、形式が正しければ取得できたもの（格子点と全項目 `null` の系列）として扱う（3.4）
- 潮位表の 404 は `ExternalCall` に差し込む `expectedStatus` で掲載なしの値に変える（INFO）。気象・海洋の 404 は `UPSTREAM_ERROR`
- 失敗のたびに WARN を 1 回出す（ソース名、理由、HTTP ステータス、かかった時間、座標と期間。潮位表は地点記号と年）。成功は INFO（件数と時間）。応答の本文は出さない
- 時間切れは `ConditionsConfig` で `RestClient`（Bean 名 `conditionsRestClient`）の接続と読み取りに同じ値を設定する（既定 10 秒、8.3）。Spring 7 の `JdkClientHttpRequest` は 1 つのタイマーで数えるので、接続から本文の受け取りまで含めて 1 回の呼び出しが `http-timeout` で打ち切られる（research.md）。リトライはしない（ADR-0009）
- 接続先 URL は設定値にし、クライアントのテストでは `MockRestServiceServer` に差し替える（10.4）

#### 永続化アダプタ

| 項目 | 内容 |
|---|---|
| 役割 | 予報と潮位表のキャッシュ、観測地点マスタの読み書き |
| 要件 | 4.7、7.4、7.5、7.7 |

- 予報の系列は `SeriesJson`（Jackson 3）で JSON の文字列にして保存する。読めない JSON（形の変更など）は「保存結果なし」として扱い、WARN を 1 回出して取り直す
- `SeriesJson` は未知の項目・欠けた項目を読めないものにする（外部が返さなかった値なしと区別するため）。そのため系列の record に項目を足すと、デプロイの後に保存済みの予報は一度すべて取り直しになり、その間は古いデータでの代用もできない
- 書き込みは PostgreSQL の upsert（`INSERT … ON CONFLICT DO UPDATE`）で主キーごとに上書きする（同じ地点を同時に取得したときは後勝ち）。予報は保存結果の 3 列と失敗の記録の 2 列を別々に上書きし、互いに消さない。潮位表は状態・時刻・本文の 3 列をまとめて上書きする
- `TideStationAdapter` は表を毎回読む（2026 年版で 239 件。運用者の更新がすぐ反映される）
- **DB の失敗で要求全体を失敗させない**: キャッシュは作り直せるデータなので、キャッシュと観測地点マスタのアダプタは `DataAccessException` と `TransactionException`（接続できないときの `CannotCreateTransactionException`）を捕まえて WARN を1回出し、出力 port の約束に変える（読み出し → 「なし」、書き込み → 何もしない）。ログには例外の型の名前だけを出す。出力 port の Javadoc にこの約束を書く（要件 8.2、8.4 の趣旨）
- 観測地点マスタは、気象庁の一覧表の表記どおりの度・分の整数で保存し、アダプタで度に換算する（手作業の換算の誤りを避ける）

### config

#### ConditionsProperties

| キー | 既定値 | 検証 | 要件 |
|---|---|---|---|
| `letsfishing.conditions.forecast-ttl` | `2h` | 1 時間以上 3 時間以下 | 7.2 |
| `letsfishing.conditions.stale-allowance` | `12h` | 保存期間より長い | 7.6 |
| `letsfishing.conditions.failure-backoff` | `5m` | 正 | error-handling.md |
| `letsfishing.conditions.tide-not-found-ttl` | `24h` | 正 | 7.5 |
| `letsfishing.conditions.wave-grid-warning-distance-km` | `5` | 正 | 3.3 |
| `letsfishing.conditions.station-max-distance-km` | `50` | 正 | 4.3 |
| `letsfishing.conditions.http-timeout` | `10s` | 正 | 8.3 |
| `letsfishing.conditions.weather-base-url` | `https://api.open-meteo.com` | URL | 10.4 |
| `letsfishing.conditions.marine-base-url` | `https://marine-api.open-meteo.com` | URL | 10.4 |
| `letsfishing.conditions.jma-base-url` | `https://www.data.jma.go.jp` | URL | 10.4 |

- `@Validated` で起動時に検証し、誤りがあれば起動を失敗させる（error-handling.md「設定の誤りは起動時に止める」）
- ユースケースには `ConditionsSettings`（素の Java の `record`）にして渡す

## データモデル

### ドメインモデル
- 永続化する集約はない（キャッシュは作り直せるデータ、観測地点マスタは参照データ）
- `WeatherSeries`・`MarineSeries` は「今日〜3 日後」の 4 日分の時間別の値。`MarineSeries` は格子点の座標を持つ
- `TideTableYear` は 1 地点・1 年分の日ごとの毎時潮位（24 個）と満干

### 物理データモデル

**`forecast_cache`（V2）**

| 列 | 型 | 制約 | 内容 |
|---|---|---|---|
| kind | varchar(10) | PK の一部、CHECK IN ('WEATHER', 'MARINE') | 予報の種類 |
| lat_key | numeric(5,2) | PK の一部 | 0.01 度に丸めた緯度 |
| lon_key | numeric(5,2) | PK の一部 | 0.01 度に丸めた経度 |
| window_start | date | NULL 可 | 保存した 4 日分の初日 |
| fetched_at | timestamptz | NULL 可 | 取得時刻 |
| payload | text | NULL 可 | 系列の JSON |
| last_failed_at | timestamptz | NULL 可 | 最後の失敗時刻 |
| retry_not_before | timestamptz | NULL 可 | これより前は問い合わせない |

**`tide_table_cache`（V2）**

| 列 | 型 | 制約 | 内容 |
|---|---|---|---|
| station_code | varchar(2) | PK の一部 | 地点記号 |
| year | smallint | PK の一部 | 年 |
| status | varchar(15) | NOT NULL、CHECK IN ('FOUND', 'NOT_PUBLISHED', 'FAILED') | 状態 |
| checked_at | timestamptz | NOT NULL | 取得・確認・失敗の時刻 |
| content | text | NULL 可 | 潮位表のテキスト（FOUND のとき） |

**`tide_station`（V3）**

| 列 | 型 | 制約 | 内容 |
|---|---|---|---|
| code | varchar(2) | PK | 地点記号 |
| name | varchar(50) | NOT NULL | 地点名 |
| latitude_deg | smallint | NOT NULL、CHECK 0〜90 | 緯度の度（一覧表の表記どおり、北緯） |
| latitude_min | smallint | NOT NULL、CHECK 0〜59 | 緯度の分 |
| longitude_deg | smallint | NOT NULL、CHECK 0〜180 | 経度の度（東経） |
| longitude_min | smallint | NOT NULL、CHECK 0〜59 | 経度の分 |
| source_year | smallint | NOT NULL | 元にした掲載地点一覧表の年版（例: 2026） |

- 3 つの表は `conditions` の永続化アダプタだけが読み書きする。他モジュールの表への外部キーは張らない
- キャッシュの表は失ってよい（deployment.md「キャッシュのテーブルは復元できなくてもよい」）

## エラー処理

### 方針
steering の error-handling.md に従う。この機能に固有の点だけを書く。

| 場面 | 分類 | 呼び出し元への返し方 | ログ |
|---|---|---|---|
| 期間・座標・地点コードの誤り（1.3〜1.6） | 業務ルールの違反 | `InvalidConditionsQueryException`（コードは上の表） | DEBUG |
| 外部の時間切れ・429・5xx・接続の失敗（8.2、8.3） | 外部ソースの障害 | そのソースを `MISSING`（許容期間内の古い保存結果があれば `OK` で `stale`） | WARN（クライアントで1回） |
| 想定外の形式（8.5） | 外部ソースの障害 | `MALFORMED_RESPONSE` で `MISSING` | WARN（JSON の形式はクライアント、潮位表の形式は `TideTableSource` で1回） |
| 潮位表の掲載なし（404） | 外部ソースの障害（想定内） | 潮汐は代替（`NOT_PUBLISHED`） | INFO |
| キャッシュの読み出しの失敗（DB の障害） | 劣化（キャッシュは作り直せるデータ） | 保存結果なしとして外部から取得する。控える期間・掲載なしの記録も読めないものとして扱う | WARN（キャッシュのアダプタで1回） |
| キャッシュの書き込みの失敗（DB の障害） | 劣化 | 取得した値をそのまま使って結果を返す（次回また取得する） | WARN（キャッシュのアダプタで1回） |
| 観測地点マスタの読み出しの失敗（DB の障害） | 劣化 | 地点を選べないものとして潮汐を代替にする（理由 `UPSTREAM_ERROR`）。指定の地点コードがあれば、名称・座標なしでその地点を使う | WARN |
| 取得の方針が投げた想定外の例外（バグ） | 想定外 | 欠損にせずそのまま上げる | ERROR（共通のハンドラで1回） |

- 古い保存結果で代用するときは、ログを足さない（WARN は失敗した時点でクライアントが 1 回出している）

### 監視
- 外部ソースの WARN には、ソース名、理由、HTTP ステータス、かかった時間、座標と期間を含める（error-handling.md）
- 利用上限（429）が続く場合は、控える期間を延ばすか、保存期間を延ばす（見直しの条件）

## テスト戦略

### 単体テスト（Spring を起動しない）
- `ConditionsQueryRule`: 今日・3 日後の境界、昨日・4 日後を拒否（1.3）、開始日 > 終了日（1.4）、座標の境界（1.5）、地点コード `AB`・`A1` 可、`ab`・`A`・`ABC` 不可（1.6）
- `TideTableParser`: 実データの断片で、毎時潮位 24 個、満干の時刻と潮位、空き枠の除外（4.4、4.6）。136 文字でない行・地点記号の違いを形式の誤りにする
- `TideExtremaEstimator`: 正弦波の系列で極大・極小が 1 日 4 回以内で推定される（5.4）
- `SunMoonCalculator`: 東京の既知の日の出・日の入り（国立天文台の暦との差が 2 分以内）、既知の朔の日の月齢が 0〜1（6.1、6.2）。白夜にならない日本の範囲でも、算出できない場合に `null` を返す経路（6.4）
- `TidePhaseTable`: 月齢 0〜29.9 の全区間が文書の表と一致する（6.3）
- `GeoDistance`・`NearestStationSelector`: 既知の 2 点の距離、上限 50 km の境界（4.2、4.3）
- `ConditionsAssembler`: 時刻の軸が期間 × 24、値なしは `null`（1.1、1.2、2.3、3.4）。一部の日だけ潮位表がそろうと代替になり混ざらない（5.3）。代替の満干に推定の印（5.4）。潮位がどちらもないと `MISSING`（5.5）。出典が使ったソースだけになる（9.1〜9.3）。格子点の距離で警告（3.3）
- `CachedForecastSource`（フェイクのキャッシュと取得）: 保存期間内は取得しない（7.1）、期間切れで取り直す（7.3）、失敗で許容期間内なら古い結果（7.6）、控える期間内は取得しない、`Retry-After` の反映
- `TideTableSource`: 年ごとに 1 回（7.4）、掲載なしの記録の 24 時間（7.5）、年をまたぐ期間で 2 年分
- `MarineConditionsService`: すべてのソースが失敗しても算出値と全 `MISSING` の結果（8.4）、1 つの失敗で他は返る（8.2）、検証の失敗で例外

### 結合テスト
- 外部 API のクライアント（`MockRestServiceServer`、実データのフィクスチャ）: 要求の URL とパラメータ（`wind_speed_unit=ms`、`timezone`、1 回の呼び出しに全変数、2.2）、正常な変換、`null` の保持、5xx・429（`Retry-After`）・時間切れ・壊れた JSON・配列の長さの不一致をそれぞれの `SourceProblem` に変える（8.3、8.5）、潮位表の 404 を掲載なしにする
- 永続化アダプタ（Testcontainers）: マイグレーションが通る。予報と潮位表の保存・読み出し・上書き・失敗の記録。アプリのコンテキストを起動し直しても保存結果を読める（7.7）。観測地点マスタの初期データの件数が一覧表の地点数と一致し、全地点の地点記号が 2 文字で重複しない。度・分から度への換算（例: 45°24′ → 45.4）と、数件の地点（稚内 WN など）の座標が一覧表と一致する（4.7）
- 規約の検査: `ModularityTest`（`conditions` が `allowedDependencies` を明示し `spots` に依存しない、1.7）、`HexagonalArchitectureTest`
- 全体の起動（`ConditionsApplicationIntegrationTest`）: `MarineConditionsUseCase` の Bean ができ、外部 API の接続先をテスト内のループバックの HTTP サーバーに向けた状態で（本番と同じ時間切れ付きの `conditionsRestClient` を通すため）、`get` が結果を返す、外部の失敗が欠損になる、2 回目は外部に問い合わせない
- 文書: `ConditionsDataFormatDocumentTest`（公開 API の型・項目・列挙値が形式の文書に現れる）、`TidePhaseTableTest`（文書の潮回りの表と一致）。Gradle の `test` は docs を入力に宣言していないので、文書だけを変えたときは `--rerun` で流す

### E2E テスト
- 画面がないので、この spec では追加しない（spot-comparison の画面で確かめる）

## セキュリティ

- 外部への要求に利用者の入力をそのまま渡さない。座標は数値、地点コードは `^[A-Z0-9]{2}$` で検証済みの値だけを URL に入れる
- 外部の応答はすべて検証してから使う（形式の誤りは欠損にする）。潮位表のテキストは解析だけに使い、画面に出さない
- 秘密情報は使わない（3 つの外部 API はキーなし）

## 性能

- 保存結果がある場合は外部に問い合わせず、DB の読み出しだけで返す
- 保存結果がない場合の待ち時間の上限は、並行取得により約 10 秒。ただし期間が年をまたぎ、潮位表の保存結果がないときは、2 年分を順に取得するので最大約 20 秒（年末年始に限られるので受け入れる）
- 外部への呼び出しは、地点ごとに保存期間（既定 2 時間）あたり気象・海洋の 2 回。Open-Meteo の上限（約 10,000 回/日）に対して十分小さい
- 見直しの条件: 地点の数が増えてキャッシュの行が増え続ける、利用上限に近づく、要求の待ち時間が問題になる（事前取得のバッチ化を検討する）

## 人向けの文書（docs）

- `docs/architecture/conditions-data-format.md` を新しく作る: 結果の形式（版 1）、項目ごとの単位、値なしの表し方、取得状態の意味、潮位の基準面の違い、月齢と潮回りの対応表（要件 6.3、10.1）
- `docs/architecture/data-model.md` に conditions の 3 つの表を足す
- `docs/operations/tide-stations.md` を新しく作る: 初期データの出典（2026 年版の掲載地点一覧表）、一覧表から INSERT 文を作る手順、翌年の版への更新（地点の追加・削除と `source_year` の更新）の SQL の例
