# Design Document: marine-conditions

## Overview
**Purpose**: 座標と 1〜4 日分（今日〜3 日後）の期間を受け取り、Open-Meteo（気象予報・海洋予報）と気象庁潮位表から取得した値、および算出値（日の出・日の入り、月齢と潮回り）を、単位と欠損の扱いを統一した時間別・日別の条件データ（`MarineConditions`）として返す。
**Users**: spot-comparison（比較画面・採点）が公開サービス `ConditionsService.get_conditions` を通じて利用する。運用者は設定値と観測地点マスタ（CSV）を管理する。
**Impact**: 新規の機能パッケージ `app/conditions/` と SQLite のキャッシュテーブル 2 つを追加する。spot-registry が用意する共通基盤（`app.core`）には、機能モジュール `CONDITIONS_FEATURE`（`app/conditions/feature.py`）の起動・終了フックとして接続する。`app/main.py` の変更は 1 行のインポートと `DEFAULT_FEATURES` への追加だけである。

### Goals
- 下流が依存できる、版付きで単位明示・欠損 `None` の安定した DTO を定義する
- 外部ソースごとに独立して劣化し、取得状態（ok / missing / fallback）と出典を常に返す
- 予報は 2 時間（1〜3 時間で設定可能）、潮位表は地点・年ごとに 1 回だけ取得する
- 潮位の基準面とソースを明示し、気象庁値と代替値を 1 つの結果に混在させない

### Non-Goals
- 比較表示、参考スコア、天気コードの表示ラベル化（spot-comparison）
- 釣り場の保存、観測地点上書きコードの保存（spot-registry）
- 4 日以上先の予報、気象警報・注意報、釣果データ
- HTTP エンドポイント（JSON API）や画面の提供。本機能は Python のサービス層だけを公開する
- 登録釣り場の定期的な先読み取得

## Boundary Commitments

### This Spec Owns
- 公開 DTO 一式（`app/conditions/models.py`）と、その版 `SCHEMA_VERSION`
- 公開サービス `ConditionsService.get_conditions` と `get_attributions`、FastAPI 依存 `get_conditions_service`
- 機能モジュール定義 `CONDITIONS_FEATURE`（`app/conditions/feature.py`）と、その起動フック（サービスの組み立て）・終了フック（httpx クライアントの終了）
- Open-Meteo Forecast / Marine、気象庁潮位表テキストの取得・パース・正規化
- 潮位ソースの選択（気象庁 / フォールバック）、満干の推定、潮位基準面の表示
- 月齢・潮回りの算出と、その対応表（本書「潮回り対応表」）
- 日の出・日の入りの算出
- 観測地点マスタ（同梱 CSV）と最寄り地点の選択
- キャッシュテーブル `conditions_forecast_cache`、`conditions_tide_table_cache` の定義と読み書き
- 本機能の設定（`ConditionsSettings`、環境変数 `LETSFISHING_CONDITIONS_*`）
- 応答ごとにどの出典（`open_meteo` / `jma`）が該当するかの選択。出典の文言・リンク・ライセンスそのものは `app.core.layout.REQUIRED_ATTRIBUTIONS` が唯一の定義元であり、本機能は所有しない

### Out of Boundary
- 釣り場エンティティ、上書き地点コードの保存と入力 UI（spot-registry）
- 共通基盤: FastAPI アプリ骨格、機能モジュールの仕組み（`app.core.features`）、DB エンジン・セッションファクトリ・宣言的 Base・`TZDateTime`、`init_db`（`create_all`）の実行、共通レイアウト、出典の文言定義（`REQUIRED_ATTRIBUTIONS`）と出典フッターの描画、日本周辺の座標範囲と地点コード形式の定数（`app.core.geo`）、JST と現在時刻（`app.core.time`）、ログ設定 `configure_logging()`（spot-registry）
- 条件の比較・採点・表示、WMO 天気コードの日本語ラベル、格子点警告や欠損の画面表現（spot-comparison）
- OpenStreetMap の出典（spot-registry の地図が担当）
- 観測地点マスタの自動更新（運用者が CSV を差し替える）

### Allowed Dependencies
- 標準ライブラリ（`datetime`, `zoneinfo`, `math`, `csv`, `asyncio`）
- httpx（非同期クライアント）、Pydantic v2、pydantic-settings、astral 3.x、SQLAlchemy 2.x、anyio（FastAPI 経由）
- `app.core.features`: `FeatureModule`（`name`, `routers`, `static_mounts`, `nav_items`, `attributions`, `startup_hooks`, `shutdown_hooks`）。`StartupHook` / `ShutdownHook` は `Callable[[FastAPI], Awaitable[None] | None]`。起動フックは `init_db` の後に機能順で、終了フックは逆順で実行される。`DEFAULT_FEATURES` の順序は spots, conditions, comparison
- `app.core.db`: `Base`、`TZDateTime`（`orm` で使用）。セッションファクトリは `app.state.session_factory`（`sessionmaker`）として起動フックで受け取る。`SessionLocal` やモジュール大域のエンジンは存在しない
- `app.core.layout.REQUIRED_ATTRIBUTIONS`（キー `open_meteo`、`jma` の 2 件だけを使う。`attribution` のみ使用）
- `app.core.geo`: `JAPAN_LAT_RANGE`、`JAPAN_LON_RANGE`、`TIDE_STATION_CODE_PATTERN`
- `app.core.time`: `JST`、`now_jst()`（本機能は独自に JST を定義しない）
- 外部: Open-Meteo Forecast API、Open-Meteo Marine API、気象庁潮位表テキスト
- **禁止**: `app.spots` と `app.comparison` のインポート。`app.conditions` 内の ORM モデル・クライアント・キャッシュを他領域へ公開すること（他領域が使ってよいのは `models` / `service` / `dependencies` だけ。`feature` は `app/main.py` だけがインポートする）

### Revalidation Triggers
- `MarineConditions` 以下の DTO のフィールド名・型・意味・列挙値の変更（`SCHEMA_VERSION` を上げ、spot-comparison を再確認）
- 潮位ソース選択規則（結果単位で 1 ソース）や基準面ラベルの変更
- 潮回り対応表、月齢の基準時刻（JST 正午）の変更
- 格子点警告距離・地点選択上限距離の既定値の変更
- `get_conditions` の引数・例外の変更（spot-comparison の呼び出し側）
- `app.core` の契約の変更: `FeatureModule` のフィールド・フック型・実行順序、`app.state.session_factory`、`Base` / `TZDateTime`、`REQUIRED_ATTRIBUTIONS` のキー（`open_meteo` / `jma`）と項目の形、`app.core.geo` の定数、`app.core.time.now_jst`、`DEFAULT_FEATURES` の構成（spot-registry 側の変更で本機能を再確認）
- 実装順序の前提: 本機能の実装は spot-registry の共通基盤タスク（1.x）の完了を前提とする。純粋ロジック・パーサー・取得クライアントのタスクは並行して進められるが、`app.core` の上記名称が変わった場合はこれらのインポートも再確認する

## Architecture

### Architecture Pattern & Boundary Map
サービス層＋注入可能な取得クライアント＋純粋関数の正規化・算出。公開サービスが 3 つの外部取得を並行実行し、キャッシュを介して生データを得て、純粋関数で DTO を組み立てる。

```mermaid
graph TB
    Comparison[spot-comparison] --> Provider[ServiceProvider]
    Provider --> Service[ConditionsService]
    Service --> Registry[TideStationRegistry]
    Service --> Cache[ConditionsCache]
    Service --> OMClient[OpenMeteoClient]
    Service --> JmaClient[JmaTideTableClient]
    Service --> Assembler[ConditionsAssembler]
    Assembler --> OMParsers[OpenMeteoParsers]
    Assembler --> Resolver[TideResolver]
    Assembler --> Sun[SunCalculator]
    Assembler --> Phase[TidePhaseCalculator]
    Resolver --> JmaParser[JmaTideParser]
    Registry --> Geo[GeoCalc]
    Assembler --> Geo
    Cache --> CoreDb[app core db]
    OMClient --> OpenMeteo[Open-Meteo APIs]
    JmaClient --> JMA[JMA tide tables]
```

**Architecture Integration**:
- Selected pattern: 機能パッケージ内のレイヤー分割（steering の feature-first）。I/O（クライアント・キャッシュ）と純粋ロジック（パーサー・算出・組み立て）を分離する
- Domain/feature boundaries: `app/conditions` は座標と地点コードを引数で受け取り、`app.spots` に依存しない。外へは DTO だけを返す
- Existing patterns preserved: 単位付きフィールド名、欠損 `None`、Asia/Tokyo aware datetime、公開サービスのみを入口にする
- New components rationale: 各コンポーネントは 1 つの外部ソースか 1 つの算出規則に対応する（Components 表）
- Steering compliance: `comparison → conditions` の一方向依存、テストで外部をモック、ドメインロジックは純粋関数

**Dependency Direction（パッケージ内）**:
`models` → `settings` → `parsing/*` → `domain/*` → `clients/*`, `stations`, `cache`（+`orm`） → `assembler` → `service` → `dependencies` → `feature`
- 左のモジュールは右のモジュールをインポートしない。`models` は `app.core.time`（`JST`）以外のアプリ内モジュールをインポートしない
- `parsing/*` は `models`・`app.core.time`・標準ライブラリだけを、`domain/*` はそれに加えて `parsing/*` のデータクラス、astral（`domain/sun.py`）、`app.core.geo`（`domain/geo.py`）だけをインポートする。どちらも I/O を持たない純粋モジュール
- `app.core` のインポート範囲: `app.core.db` は `orm` と `cache`（型注釈のみ）、`app.core.features` は `feature`、`app.core.layout` は `attribution`、`app.core.geo` は `domain/geo.py` と `service`、`app.core.time` は `models`（JST）・`domain/*`・`service`。`app.core.geo` / `app.core.time` は I/O のない定数・関数モジュールなので、`domain/*` の純粋性を損なわない
- `feature` は最右端（`dependencies` の後）に位置し、`orm`・`settings`・`stations`・`clients`・`cache`・`service` を組み立てる。`app/main.py` からだけインポートされる

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Backend / Services | Python 3.12+, FastAPI（依存注入のみ） | 公開サービスと FastAPI 依存 | ルーターは持たない |
| HTTP | httpx 0.27+（`AsyncClient`） | 外部 3 ソースの取得 | タイムアウト 10 秒、リトライなし |
| Validation | Pydantic v2, pydantic-settings 2.x | DTO（frozen）と設定 | 環境変数 `LETSFISHING_CONDITIONS_*` |
| Calculation | astral 3.x | 日の出・日の入り | 月齢は自前（Meeus） |
| Data / Storage | SQLite + SQLAlchemy 2.x（`app.core` の Base） | 生応答のキャッシュ | 2 テーブル |
| Testing | pytest, anyio の pytest プラグイン（pytest-asyncio は使わない）, respx | 外部 HTTP のモック | ネットワークに出ない。DB は一時ファイルの SQLite |

## File Structure Plan

### Directory Structure
```
app/conditions/
├── __init__.py              # 公開物の再エクスポート（models の DTO、ConditionsService、get_attributions、ConditionsQueryError）
├── models.py               # 公開 DTO・列挙・SCHEMA_VERSION・日本語ラベル表・ConditionsQueryError
├── settings.py              # ConditionsSettings と load_conditions_settings()
├── attribution.py           # REQUIRED_ATTRIBUTIONS から作る出典定数（open_meteo / jma）、get_attributions()、attributions_for()
├── domain/
│   ├── __init__.py
│   ├── geo.py               # ハバーサイン距離、日本周辺範囲判定（app.core.geo の定数を使用）、座標の丸め
│   ├── sun.py               # 日の出・日の入り（astral ラッパー）
│   ├── tide_phase.py        # Meeus の朔計算、JST 正午の月齢、潮回り対応表
│   └── tide.py              # TideResolver: 潮位ソース選択、フォールバック満干推定
├── parsing/
│   ├── __init__.py
│   ├── errors.py            # SourceFormatError（パーサー共通）
│   ├── jma_tide.py          # 気象庁潮位表の固定長パーサー
│   └── open_meteo.py        # Forecast / Marine 応答 JSON のパーサー
├── clients/
│   ├── __init__.py
│   ├── errors.py            # SourceFetchError
│   ├── open_meteo.py        # OpenMeteoClient（forecast / marine の取得）
│   └── jma_tide.py          # JmaTideTableClient（年・地点ファイルの取得、404 は None）
├── stations.py              # TideStationRegistry: CSV 読み込みと最寄り・上書きの解決
├── data/
│   └── tide_stations.csv    # 観測地点マスタ（code,name,lat,lon。10 進度）
├── orm.py                   # キャッシュ用 ORM テーブル 2 つ（app.core の Base に登録、日時列は TZDateTime）
├── cache.py                 # ConditionsCache: キャッシュの読み書きと鮮度判定（evaluate_freshness）
├── assembler.py             # ConditionsAssembler: 各ソースの結果から MarineConditions を組み立てる純粋関数
├── service.py               # ConditionsService: 入力検証、並行取得、キャッシュ方針、組み立ての調停。既定の時計は app.core.time.now_jst
├── dependencies.py          # get_conditions_service(request)（FastAPI 依存。app.state.conditions_service を返す）
└── feature.py               # CONDITIONS_FEATURE と起動フック init_conditions_service / 終了フック close_conditions_service

tests/conditions/
├── conftest.py              # anyio バックエンド（asyncio）、固定時計、一時ファイル SQLite（tmp_path）、respx ルーター、サンプル CSV
├── fixtures/
│   ├── jma_tide_sample.txt  # 実データ断片（年末〜年始を含む数日分）と空き枠を含む行
│   ├── forecast_sample.json # Forecast 応答（null を含む）
│   ├── marine_sample.json   # Marine 応答（格子点座標、null を含む）
│   └── tide_stations_sample.csv
├── test_geo.py
├── test_sun.py
├── test_tide_phase.py
├── test_jma_tide_parser.py
├── test_open_meteo_parsers.py
├── test_tide_resolver.py
├── test_stations.py
├── test_clients.py
├── test_cache.py
├── test_assembler.py
├── test_feature.py          # 起動・終了フックと get_conditions_service の解決
└── test_service.py          # respx＋一時ファイル SQLite による結合テスト
```

### Modified Files
- `pyproject.toml`（spot-registry が作成）— httpx を開発依存から実行時依存へ移し、実行時依存に astral 3.x を追加する（pydantic-settings が未記載なら追加）。開発依存に respx を追加する。非同期テストは anyio の pytest プラグイン（anyio は FastAPI 経由で導入済み）を使い、pytest-asyncio は追加しない
- `app/main.py`（spot-registry が作成）— 変更は `from app.conditions.feature import CONDITIONS_FEATURE` の 1 行と、`DEFAULT_FEATURES` への `CONDITIONS_FEATURE` の追加（順序 spots, conditions, comparison）だけ。lifespan は直接編集しない。テーブル登録は `feature.py` が `app.conditions.orm` をインポートすることで `init_db` の前に行われる

## System Flows

### 条件データ取得のシーケンス
```mermaid
sequenceDiagram
    participant C as Caller
    participant S as ConditionsService
    participant R as TideStationRegistry
    participant K as ConditionsCache
    participant O as OpenMeteoClient
    participant J as JmaTideTableClient
    participant A as ConditionsAssembler
    C->>S: get_conditions lat lon dates code
    S->>S: validate input
    S->>R: resolve station
    par forecast
        S->>K: get forecast entry
        alt fresh
            K-->>S: body
        else expired or none
            S->>O: fetch forecast window
            O-->>S: body or error
            S->>K: put entry on success
        end
    and marine
        S->>K: get marine entry
        S->>O: fetch marine window if needed
    and tide
        S->>K: get tide tables per year
        S->>J: fetch year file if not cached
        J-->>S: text or not found or error
        S->>K: put ok or not found
    end
    S->>A: assemble loads
    A-->>S: MarineConditions
    S-->>C: MarineConditions
```
- 3 ソースは `asyncio.TaskGroup` 相当で並行実行し、1 ソースの失敗は他に波及させない（例外は各ロード内で `SourceLoad` に変換）
- キャッシュの読み書きは `anyio.to_thread.run_sync` で実行する（別スレッドから同じ DB に接続するため、テストもインメモリではなく一時ファイルの SQLite を使う）

### 予報キャッシュの鮮度判定
```mermaid
stateDiagram-v2
    [*] --> Lookup
    Lookup --> Fresh: entry covers range and age within ttl
    Lookup --> Fetch: no entry or expired or not covering
    Fetch --> Stored: fetch ok and parse ok
    Fetch --> StaleCheck: fetch failed
    StaleCheck --> Stale: entry covers range and age within max stale
    StaleCheck --> Missing: otherwise
    Fresh --> [*]
    Stored --> [*]
    Stale --> [*]
    Missing --> [*]
```
- 取得は成功したがパースに失敗した場合は保存せず、StaleCheck に進む（要件 8.5）
- 保存済み本文のパースに失敗した場合は、そのエントリを使えないものとして Fetch に進む

### 潮位ソースの決定
```mermaid
flowchart TD
    Start[Start] --> HasStation{station resolved}
    HasStation -- no --> FB[fallback reason no station in range]
    HasStation -- yes --> Years[load year files for requested dates]
    Years --> AllOk{all requested dates parsed}
    AllOk -- yes --> JMA[source jma datum tide table datum]
    AllOk -- no --> FB2[fallback with reason]
    FB --> Sea{marine sea level available}
    FB2 --> Sea
    Sea -- yes --> OM[source open meteo datum msl estimated extremes]
    Sea -- no --> None[source none tide missing]
```
- フォールバック理由: `no_station_in_range`、`station_not_published`（404）、`fetch_failed`、`invalid_format`、`dates_not_covered`（ファイルはあるが日付が欠ける）

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1 | 期間の時間別・日別を 1 結果で返す | ConditionsService, ConditionsAssembler | `get_conditions`, `MarineConditions` | 取得シーケンス |
| 1.2 | Asia/Tokyo 暦日と aware 時刻 | ConditionsAssembler, OpenMeteoParsers, JmaTideParser | `HourlyConditions.time` | — |
| 1.3 | 期間範囲外の拒否 | ConditionsService | `ConditionsQueryError(code="date_out_of_range")` | — |
| 1.4 | 開始日>終了日の拒否 | ConditionsService | `ConditionsQueryError(code="invalid_date_order")` | — |
| 1.5 | 座標範囲外の拒否 | ConditionsService, GeoCalc | `ConditionsQueryError(code="coordinate_out_of_range")` | — |
| 1.6 | 地点コード形式の拒否 | ConditionsService | `ConditionsQueryError(code="invalid_station_code")` | — |
| 1.7 | 釣り場情報を参照しない | ConditionsService | 引数のみの `get_conditions` | — |
| 2.1 | 風・降水・天気の時間別値 | OpenMeteoClient, OpenMeteoParsers, ConditionsAssembler | `HourlyConditions` | 取得シーケンス |
| 2.2 | 気象は 1 回の呼び出し | OpenMeteoClient, ConditionsService | `fetch_forecast`（窓取得） | 鮮度判定 |
| 2.3 | 欠損は None | OpenMeteoParsers, ConditionsAssembler | `float \| None` | — |
| 3.1 | 波・うねりの時間別値 | OpenMeteoClient, OpenMeteoParsers, ConditionsAssembler | `HourlyConditions` | 取得シーケンス |
| 3.2 | 格子点座標と距離 | OpenMeteoParsers, GeoCalc, ConditionsAssembler | `MarineGridPoint` | — |
| 3.3 | 遠方格子点フラグ | ConditionsAssembler, ConditionsSettings | `MarineGridPoint.is_far` | — |
| 3.4 | 波の欠損は None | OpenMeteoParsers | `float \| None` | — |
| 4.1 | 上書き地点の使用 | TideStationRegistry | `StationSelection.OVERRIDE` | 潮位ソース決定 |
| 4.2 | 最寄り地点の自動選択 | TideStationRegistry, GeoCalc | `TideStationRef` | 潮位ソース決定 |
| 4.3 | 選択上限距離 | TideStationRegistry, ConditionsSettings | `station_max_distance_km` | 潮位ソース決定 |
| 4.4 | 時間別潮位と満干 4 回 | JmaTideParser, TideResolver, ConditionsAssembler | `tide_cm`, `high_tides`, `low_tides` | 潮位ソース決定 |
| 4.5 | 潮位表基準面の明示 | TideResolver, ConditionsModels | `TideInfo.datum`, `datum_label_ja` | — |
| 4.6 | 空き枠を含めない | JmaTideParser | `JmaTideDay` | — |
| 4.7 | 更新可能な地点マスタ | TideStationRegistry | `tide_stations.csv`, `station_master_path` | — |
| 5.1 | 海面高度でのフォールバック | TideResolver, OpenMeteoParsers | `TideSource.OPEN_METEO` | 潮位ソース決定 |
| 5.2 | 代替・基準面・理由の明示 | TideResolver | `TideInfo.fallback_reason`, `SourceState.FALLBACK` | 潮位ソース決定 |
| 5.3 | 2 ソースを混在させない | TideResolver | 結果単位の単一ソース規則 | 潮位ソース決定 |
| 5.4 | 推定満干 | TideResolver | `TideExtreme.estimated` | 潮位ソース決定 |
| 5.5 | 潮汐の全欠損 | TideResolver, ConditionsAssembler | `TideInfo.source=None`, `SourceState.MISSING` | 潮位ソース決定 |
| 6.1 | 日の出・日の入り | SunCalculator | `DailyConditions.sunrise/sunset` | — |
| 6.2 | 正午月齢と潮回り | TidePhaseCalculator | `moon_age_days`, `tide_phase` | — |
| 6.3 | 対応表の文書化と一致 | TidePhaseCalculator | 潮回り対応表 | — |
| 6.4 | 算出不能時 None | SunCalculator | `datetime \| None` | — |
| 6.5 | 外部なしで算出 | ConditionsAssembler, SunCalculator, TidePhaseCalculator | — | — |
| 7.1 | 近接座標の再利用 | ConditionsService, ConditionsCache, GeoCalc | `round_coord`, `evaluate_freshness` | 鮮度判定 |
| 7.2 | TTL 1〜3 時間・既定 2 時間 | ConditionsSettings | `forecast_ttl_minutes` | 鮮度判定 |
| 7.3 | 期限切れで再取得 | ConditionsService, ConditionsCache | `evaluate_freshness` | 鮮度判定 |
| 7.4 | 潮位表は地点・年で 1 回 | ConditionsService, ConditionsCache, JmaTideTableClient | `conditions_tide_table_cache` | 取得シーケンス |
| 7.5 | 404 の否定キャッシュ | ConditionsCache, ConditionsService | `status="not_found"`, `tide_not_found_ttl_hours` | 取得シーケンス |
| 7.6 | 許容期間内の古いデータ | ConditionsService, ConditionsCache | `SourceStatus.is_stale`, `max_stale_minutes` | 鮮度判定 |
| 7.7 | 再起動後も再利用 | ConditionsCache | SQLite テーブル | — |
| 8.1 | ソースごとの状態 | ConditionsAssembler | `SourceStatus` | — |
| 8.2 | 部分失敗で全体を失敗させない | ConditionsService | `SourceLoad` | 取得シーケンス |
| 8.3 | 10 秒タイムアウト | OpenMeteoClient, JmaTideTableClient, ConditionsSettings | `http_timeout_s` | — |
| 8.4 | 全ソース欠損時の結果 | ConditionsService, ConditionsAssembler | `SourceState.MISSING` | — |
| 8.5 | 形式不正は欠損 | OpenMeteoParsers, JmaTideParser | `SourceFormatError` | 鮮度判定 |
| 9.1 | 使ったソースの出典 | AttributionCatalog, ConditionsAssembler | `MarineConditions.attributions` | — |
| 9.2 | Open-Meteo の出典 | AttributionCatalog | `Attribution` | — |
| 9.3 | 気象庁の出典 | AttributionCatalog | `Attribution` | — |
| 9.4 | 全出典の一覧 | AttributionCatalog | `get_attributions()` | — |
| 10.1 | 形式の文書化と版 | ConditionsModels | `SCHEMA_VERSION`, `schema_version` | — |
| 10.2 | 単位付き名・欠損 None | ConditionsModels | DTO フィールド命名 | — |
| 10.3 | 要求値を結果に含める | ConditionsModels, ConditionsAssembler | `MarineConditions.query` | — |
| 10.4 | 外部の差し替え | OpenMeteoClient, JmaTideTableClient, ServiceProvider | httpx クライアント注入 | — |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies (P0/P1) | Contracts |
|-----------|--------------|--------|--------------|--------------------------|-----------|
| ConditionsModels | 公開 DTO | 下流向けの結果形式と列挙 | 1.2, 4.5, 10.1, 10.2, 10.3 | Pydantic (P0) | State |
| ConditionsSettings | 設定 | TTL・しきい値・URL・タイムアウト | 3.3, 4.3, 7.2, 7.5, 7.6, 8.3 | pydantic-settings (P0) | State |
| AttributionCatalog | 出典 | ソースごとの出典情報 | 9.1, 9.2, 9.3, 9.4 | ConditionsModels (P0) | Service |
| GeoCalc | 純粋算出 | 距離・範囲判定・丸め | 1.5, 3.2, 4.2, 7.1 | — | Service |
| SunCalculator | 純粋算出 | 日の出・日の入り | 6.1, 6.4, 6.5 | astral (P0) | Service |
| TidePhaseCalculator | 純粋算出 | 正午月齢と潮回り | 6.2, 6.3, 6.5 | — | Service |
| JmaTideParser | パース | 固定長テキスト → 日別潮位 | 1.2, 4.4, 4.6, 8.5 | — | Service |
| OpenMeteoParsers | パース | JSON → 時間別系列・格子点 | 1.2, 2.1, 2.3, 3.1, 3.2, 3.4, 5.1, 8.5 | ConditionsModels (P0) | Service |
| TideResolver | 純粋算出 | 潮位ソース選択と満干推定 | 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5 | JmaTideParser (P0), OpenMeteoParsers (P0) | Service |
| TideStationRegistry | マスタ | CSV 読み込みと地点解決 | 4.1, 4.2, 4.3, 4.7 | GeoCalc (P0) | Service |
| OpenMeteoClient | 外部取得 | Forecast / Marine の取得 | 2.1, 2.2, 3.1, 8.3, 10.4 | httpx (P0), Open-Meteo (P0) | Service |
| JmaTideTableClient | 外部取得 | 潮位表ファイルの取得 | 4.4, 7.4, 8.3, 10.4 | httpx (P0), 気象庁 (P0) | Service |
| ConditionsCache | 永続化 | 生応答の保存と鮮度判定 | 7.1, 7.3, 7.4, 7.5, 7.6, 7.7 | app.core.db (P0) | Service, State |
| ConditionsAssembler | 組み立て | 各ロード結果 → MarineConditions | 1.1, 1.2, 2.1, 3.1, 3.2, 3.3, 6.5, 8.1, 8.4, 9.1, 10.3 | 純粋モジュール群 (P0) | Service |
| ConditionsService | 公開サービス | 入力検証・並行取得・調停 | 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 2.2, 7.1, 7.3, 7.4, 7.5, 7.6, 8.2, 8.4 | 上記すべて (P0) | Service |
| ServiceProvider | 結線 | 機能モジュール定義、起動・終了フック、FastAPI 依存 | 7.7, 10.4 | app.core.features (P0), app.core.db (P0) | Service |

### 公開 DTO

#### ConditionsModels

| Field | Detail |
|-------|--------|
| Intent | 下流（spot-comparison）が依存する唯一の結果形式 |
| Requirements | 1.2, 4.5, 10.1, 10.2, 10.3 |

**Responsibilities & Constraints**
- すべての DTO は Pydantic v2 の `BaseModel`（`model_config = ConfigDict(frozen=True)`）
- 数値フィールドは単位を名前に含め、欠損は `None`。0・`9999`・`999` を欠損の代わりに使わない
- `datetime` はすべて `app.core.time.JST`（Asia/Tokyo）付き。naive な値を持たない（モデル検証で拒否）
- 列挙値は英語識別子、日本語表示は `*_LABELS_JA` 表で提供する
- 互換性: フィールド追加は `SCHEMA_VERSION` のマイナー版（`"1.1"`）、削除・意味変更はメジャー版（`"2.0"`）

**Contracts**: State [x]

##### 列挙と定数
```python
SCHEMA_VERSION: Final[str] = "1.0"
TIMEZONE_NAME: Final[str] = "Asia/Tokyo"

class TidePhase(StrEnum):
    SPRING = "spring"    # 大潮
    MIDDLE = "middle"    # 中潮
    NEAP = "neap"        # 小潮
    LONG = "long"        # 長潮
    YOUNG = "young"      # 若潮

TIDE_PHASE_LABELS_JA: Final[Mapping[TidePhase, str]]  # {SPRING: "大潮", MIDDLE: "中潮", NEAP: "小潮", LONG: "長潮", YOUNG: "若潮"}

class SourceKind(StrEnum):
    FORECAST = "forecast"   # Open-Meteo Forecast（風・降水・天気）
    MARINE = "marine"       # Open-Meteo Marine（波・うねり）
    TIDE = "tide"           # 潮汐（気象庁 or フォールバック）

class SourceState(StrEnum):
    OK = "ok"
    MISSING = "missing"
    FALLBACK = "fallback"   # TIDE のみで使う

class TideSource(StrEnum):
    JMA = "jma"
    OPEN_METEO = "open_meteo"

class TideDatum(StrEnum):
    JMA_TIDE_TABLE_DATUM = "jma_tide_table_datum"   # 潮位表基準面
    MSL = "msl"                                     # 平均海面

TIDE_DATUM_LABELS_JA: Final[Mapping[TideDatum, str]]  # {JMA_TIDE_TABLE_DATUM: "潮位表基準面", MSL: "平均海面"}

class StationSelection(StrEnum):
    OVERRIDE = "override"
    NEAREST = "nearest"

class TideFallbackReason(StrEnum):
    NO_STATION_IN_RANGE = "no_station_in_range"
    STATION_NOT_PUBLISHED = "station_not_published"
    FETCH_FAILED = "fetch_failed"
    INVALID_FORMAT = "invalid_format"
    DATES_NOT_COVERED = "dates_not_covered"
```

##### DTO（`MarineConditions` 以下）
```python
class ConditionsQuery(BaseModel):          # 要求値のエコー（10.3）
    lat: float
    lon: float
    start_date: date
    end_date: date
    tide_station_code: str | None

class HourlyConditions(BaseModel):
    time: datetime                         # Asia/Tokyo aware、毎正時（0〜23 時）
    wind_speed_ms: float | None            # 10 m 高度の風速 m/s
    wind_direction_deg: float | None       # 風が吹いてくる方位 0〜360 度（北=0、時計回り）
    wind_gust_ms: float | None             # 最大瞬間風速 m/s
    precipitation_mm: float | None         # その時刻までの 1 時間降水量 mm
    weather_code: int | None               # WMO 天気コード
    wave_height_m: float | None            # 有義波高 m
    wave_direction_deg: float | None       # 波が来る方位 度
    wave_period_s: float | None            # 平均波周期 秒
    swell_wave_height_m: float | None
    swell_wave_direction_deg: float | None
    swell_wave_period_s: float | None
    tide_cm: float | None                  # 潮位 cm。基準面は MarineConditions.tide.datum

class TideExtreme(BaseModel):
    time: datetime                         # Asia/Tokyo aware
    tide_cm: float                         # 基準面は MarineConditions.tide.datum
    estimated: bool                        # True: フォールバック系列から推定（1 時間分解能）

class DailyConditions(BaseModel):
    date: date
    sunrise: datetime | None
    sunset: datetime | None
    moon_age_days: float | None            # JST 正午の月齢（小数第 1 位に丸め）
    tide_phase: TidePhase | None
    high_tides: list[TideExtreme]          # 時刻昇順、最大 4。潮汐欠損時は空
    low_tides: list[TideExtreme]           # 同上

class MarineGridPoint(BaseModel):
    lat: float                             # Marine API が実際に使った格子点
    lon: float
    distance_km: float                     # 要求座標（丸め前）からの距離
    is_far: bool                           # distance_km >= far_threshold_km
    far_threshold_km: float

class TideStationRef(BaseModel):
    code: str
    name: str | None                       # 上書きコードがマスタにない場合 None
    lat: float | None
    lon: float | None
    distance_km: float | None
    selection: StationSelection

class TideInfo(BaseModel):
    source: TideSource | None              # None = 潮汐データなし
    datum: TideDatum | None
    datum_label_ja: str | None             # "潮位表基準面" / "平均海面"
    station: TideStationRef | None         # 解決できた地点（フォールバック時も参考として残す）
    fallback_reason: TideFallbackReason | None   # source が JMA 以外のとき設定

class SourceStatus(BaseModel):
    source: SourceKind
    state: SourceState
    fetched_at: datetime | None            # 外部から取得した時刻（Asia/Tokyo aware）
    is_stale: bool                         # TTL 切れの保存値を使った
    message: str | None                    # 失敗・フォールバック理由の短文

class Attribution(BaseModel):
    provider: Literal["open_meteo", "jma"]
    text: str
    url: str
    license: str | None

class MarineConditions(BaseModel):
    schema_version: str                    # SCHEMA_VERSION
    query: ConditionsQuery
    generated_at: datetime                 # Asia/Tokyo aware
    timezone: Literal["Asia/Tokyo"]
    hourly: list[HourlyConditions]         # 期間の日数×24、時刻昇順、欠けた時刻も行を持つ
    daily: list[DailyConditions]           # 期間の日数、日付昇順
    marine_grid: MarineGridPoint | None    # Marine 欠損時 None
    tide: TideInfo
    sources: list[SourceStatus]            # FORECAST, MARINE, TIDE の順に常に 3 件
    attributions: list[Attribution]        # 値の作成に使ったソースのみ

class ConditionsQueryError(ValueError):
    code: Literal["date_out_of_range", "invalid_date_order",
                  "coordinate_out_of_range", "invalid_station_code"]
```
- Invariants: `len(hourly) == 24 * 日数`、`len(daily) == 日数`。`tide.source is None` ならすべての `tide_cm` が `None` かつ満干が空。`tide.source == JMA` なら `estimated` はすべて `False`

### 設定・出典

#### ConditionsSettings
| Field | Detail |
|-------|--------|
| Intent | 本機能の調整値を外出しする |
| Requirements | 3.3, 4.3, 7.2, 7.5, 7.6, 8.3 |

```python
class ConditionsSettings(BaseSettings):   # env_prefix="LETSFISHING_CONDITIONS_"
    forecast_ttl_minutes: int = Field(120, ge=60, le=180)
    max_stale_minutes: int = Field(720, ge=0)
    tide_not_found_ttl_hours: int = Field(24, ge=1)
    far_grid_threshold_km: float = Field(5.0, gt=0)
    station_max_distance_km: float = Field(50.0, gt=0)
    http_timeout_s: float = Field(10.0, gt=0, le=10.0)
    cache_coord_decimals: int = Field(2, ge=1, le=4)
    forecast_base_url: str = "https://api.open-meteo.com/v1/forecast"
    marine_base_url: str = "https://marine-api.open-meteo.com/v1/marine"
    jma_tide_base_url: str = "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt"
    station_master_path: Path = <package>/data/tide_stations.csv
    user_agent: str = "LetsFishing/0.1 (personal non-commercial)"

def load_conditions_settings() -> ConditionsSettings
```
- 範囲外の設定値は起動時の検証エラーにする（例: TTL 30 分）

#### AttributionCatalog
| Field | Detail |
|-------|--------|
| Intent | ソースごとの出典表示を 1 か所で定義する |
| Requirements | 9.1, 9.2, 9.3, 9.4 |

```python
# 文言・リンク・ライセンスは app.core.layout.REQUIRED_ATTRIBUTIONS（キー open_meteo / jma）から写す。本モジュールに文字列を書かない
def _from_core(key: Literal["open_meteo", "jma"]) -> Attribution      # REQUIRED_ATTRIBUTIONS の該当項目の text / url / ライセンス注記を Attribution に変換
OPEN_METEO_ATTRIBUTION: Final[Attribution] = _from_core("open_meteo")   # provider="open_meteo"
JMA_TIDE_ATTRIBUTION: Final[Attribution] = _from_core("jma")            # provider="jma"
def get_attributions() -> list[Attribution]                  # 常に [OPEN_METEO, JMA]（9.4）
def attributions_for(used: set[Literal["open_meteo", "jma"]]) -> list[Attribution]   # 9.1
```
- 期待される値（要件 9.2、9.3 の確認対象）: Open-Meteo は「Weather data by Open-Meteo.com」・https://open-meteo.com/・CC BY 4.0、気象庁は「出典：気象庁ホームページ（潮位表）を加工して作成」・https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php・政府標準利用規約 2.0。いずれも `REQUIRED_ATTRIBUTIONS` 側で定義される。単体テストでは写した結果が core の項目と一致し、これらの値を含むことを確認する
- 出典フッターは spot-registry が `REQUIRED_ATTRIBUTIONS` から描画するため、本機能は `FeatureModule.attributions` を空のままにする
- `used` は Assembler が決める: Forecast / Marine のどちらかが OK（古いデータ含む）または潮汐がフォールバックなら `open_meteo`、潮汐が JMA なら `jma`

### 純粋算出

#### GeoCalc / SunCalculator / TidePhaseCalculator
| Field | Detail |
|-------|--------|
| Intent | I/O を持たない距離・天文計算 |
| Requirements | 1.5, 3.2, 4.2, 6.1, 6.2, 6.3, 6.4, 6.5, 7.1 |

```python
# domain/geo.py
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float   # 地球半径 6371.0 km
def is_within_japan_area(lat: float, lon: float) -> bool   # app.core.geo の JAPAN_LAT_RANGE / JAPAN_LON_RANGE（両端含む）で判定。数値を本機能に重複定義しない
def round_coord(value: float, decimals: int) -> float

# domain/sun.py
def sun_times(lat: float, lon: float, day: date) -> tuple[datetime | None, datetime | None]
    # astral Observer + tzinfo=app.core.time.JST。ValueError 時は該当値を None

# domain/tide_phase.py
def previous_new_moon(at_utc: datetime) -> datetime        # Meeus 第 49 章。at_utc 以前の直近の朔（UTC aware）
def moon_age_at_jst_noon(day: date) -> float               # (day の 12:00 JST − 直前の朔) を日数で
def tide_phase_for_moon_age(moon_age_days: float) -> TidePhase   # 下表を使う
```

**潮回り対応表**（月齢＝JST 正午時点の朔からの経過日数。整数部で引く。旧暦日 ≒ 整数部＋1 の慣用表に対応）

| 月齢の整数部 | 潮回り |
|-------------|--------|
| 0, 1, 2 | 大潮 |
| 3, 4, 5 | 中潮 |
| 6, 7, 8 | 小潮 |
| 9 | 長潮 |
| 10 | 若潮 |
| 11, 12 | 中潮 |
| 13, 14, 15, 16 | 大潮 |
| 17, 18, 19 | 中潮 |
| 20, 21, 22 | 小潮 |
| 23 | 長潮 |
| 24 | 若潮 |
| 25, 26, 27 | 中潮 |
| 28, 29 | 大潮 |

- 整数部が 29 を超えることはない（朔望月 ≈ 29.53 日）。防御的に 29 に丸める
- 同じ表を `domain/tide_phase.py` のモジュール docstring と定数として持ち、テストで全 30 値を表と照合する（6.3）

### パース

#### JmaTideParser
| Field | Detail |
|-------|--------|
| Intent | 気象庁潮位表テキストを列位置で切り出す |
| Requirements | 1.2, 4.4, 4.6, 8.5 |

```python
@dataclass(frozen=True)
class JmaTideDay:
    day: date
    station_code: str
    hourly_cm: tuple[int | None, ...]                 # 長さ 24（0〜23 時）
    highs: tuple[tuple[datetime, int], ...]          # 空き枠を除いた最大 4 件、Asia/Tokyo aware
    lows: tuple[tuple[datetime, int], ...]

# SourceFormatError は parsing/errors.py に定義（OpenMeteoParsers と共用）

def parse_jma_tide_text(text: str, expected_station: str) -> dict[date, JmaTideDay]
```
- 列位置（1 始まり）: 1〜72 毎時潮位（3 文字×24）、73〜78 YYMMDD（各 2 文字、空白埋め）、79〜80 地点記号、81〜108 満潮 4 組（HHMM 4 文字＋潮位 3 文字）、109〜136 干潮 4 組
- 各フィールドは切り出し後に `strip()` して整数化（負値あり）。空白区切りで分割しない
- 満干の時刻 `9999` または潮位 `999` の組は除外する。毎時潮位の `999` は `None`
- 年は 2000＋YY。行末の改行と行末空白は除去したうえで 136 文字未満の行、地点記号の不一致、数値化できない列は `SourceFormatError`
- 空行は無視する

#### OpenMeteoParsers
| Field | Detail |
|-------|--------|
| Intent | Open-Meteo の JSON を時刻付き系列にする |
| Requirements | 1.2, 2.1, 2.3, 3.1, 3.2, 3.4, 5.1, 8.5 |

```python
@dataclass(frozen=True)
class ForecastSeries:
    times: tuple[datetime, ...]                       # Asia/Tokyo aware
    wind_speed_ms: tuple[float | None, ...]
    wind_direction_deg: tuple[float | None, ...]
    wind_gust_ms: tuple[float | None, ...]
    precipitation_mm: tuple[float | None, ...]
    weather_code: tuple[int | None, ...]

@dataclass(frozen=True)
class MarineSeries:
    grid_lat: float
    grid_lon: float
    times: tuple[datetime, ...]
    wave_height_m: tuple[float | None, ...]
    wave_direction_deg: tuple[float | None, ...]
    wave_period_s: tuple[float | None, ...]
    swell_wave_height_m: tuple[float | None, ...]
    swell_wave_direction_deg: tuple[float | None, ...]
    swell_wave_period_s: tuple[float | None, ...]
    sea_level_cm: tuple[float | None, ...]            # sea_level_height_msl(m) × 100

def parse_forecast(body: str) -> ForecastSeries      # SourceFormatError
def parse_marine(body: str) -> MarineSeries          # SourceFormatError
```
- `utc_offset_seconds != 32400`、`hourly.time` 欠落、配列長の不一致、数値でない要素（`null` 以外）は `SourceFormatError`
- `hourly_units` の風速単位が `m/s` でない場合も `SourceFormatError`

#### TideResolver
| Field | Detail |
|-------|--------|
| Intent | 潮位ソースを結果単位で 1 つに決め、時間別潮位と満干を用意する |
| Requirements | 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5 |

```python
@dataclass(frozen=True)
class JmaTideLoad:
    days: Mapping[date, JmaTideDay]                   # 取得・パースできた日
    failure: TideFallbackReason | None                # 年ファイル単位の失敗理由（最初のもの）

@dataclass(frozen=True)
class TideResolution:
    info: TideInfo
    hourly_cm: Mapping[datetime, float]               # 期間内の毎正時 → cm
    highs: Mapping[date, list[TideExtreme]]
    lows: Mapping[date, list[TideExtreme]]
    state: SourceState                                # OK / FALLBACK / MISSING
    message: str | None

def resolve_tide(dates: Sequence[date], station: TideStationRef | None,
                 no_station_reason: TideFallbackReason | None,
                 jma: JmaTideLoad | None, marine: MarineSeries | None) -> TideResolution
def estimate_extremes(times: Sequence[datetime], values: Sequence[float | None]) -> tuple[list[TideExtreme], list[TideExtreme]]
```
- `jma` が要求日をすべて含むとき: `source=JMA`、`datum=JMA_TIDE_TABLE_DATUM`、`state=OK`
- 1 日でも欠けると `marine.sea_level_cm` に非 `None` 値があれば `source=OPEN_METEO`、`datum=MSL`、`state=FALLBACK`、理由は `jma.failure`（なければ `DATES_NOT_COVERED`）または `no_station_reason`
- どちらもなければ `source=None`、`state=MISSING`、`hourly_cm` は空、満干は空
- `estimate_extremes`: 取得窓全体（4 日分）の系列で `v[i-1] < v[i] >= v[i+1]` を極大、`v[i-1] > v[i] <= v[i+1]` を極小とする（`None` を挟む点は対象外）。要求日に入るものだけを返し `estimated=True`

### マスタ

#### TideStationRegistry
| Field | Detail |
|-------|--------|
| Intent | 観測地点マスタを読み込み、上書きまたは最寄りで地点を決める |
| Requirements | 4.1, 4.2, 4.3, 4.7 |

```python
@dataclass(frozen=True)
class TideStation:
    code: str
    name: str
    lat: float
    lon: float

@dataclass(frozen=True)
class StationResolution:
    station: TideStationRef | None
    no_station_reason: TideFallbackReason | None      # NO_STATION_IN_RANGE

class TideStationRegistry:
    def __init__(self, stations: Sequence[TideStation], max_distance_km: float) -> None
    @classmethod
    def from_csv(cls, path: Path, max_distance_km: float) -> "TideStationRegistry"
    def resolve(self, lat: float, lon: float, override_code: str | None) -> StationResolution
```
- CSV: UTF-8、ヘッダー `code,name,lat,lon`、緯度経度は 10 進度。重複コード・欠損列は読み込みエラー（起動時に検出）
- 上書きあり: マスタにあればその属性と距離、なければ `name/lat/lon/distance_km=None` で `selection=OVERRIDE`（マスタが古くてもコードを優先して試す）。上書き時は上限距離を適用しない
- 上書きなし: 最寄り地点。`station_max_distance_km` を超えれば `station=None, no_station_reason=NO_STATION_IN_RANGE`
- 更新: 運用者が CSV を差し替えて再起動する（または `station_master_path` で別ファイルを指定）。ServiceProvider がプロセス内で 1 回だけ読み込む
- 初期データ: 気象庁「潮位表 掲載地点一覧表」（2026 年版）の全地点を度分から 10 進度に変換して作成する

### 外部取得

#### OpenMeteoClient / JmaTideTableClient
| Field | Detail |
|-------|--------|
| Intent | HTTP 取得だけを行い、本文テキストを返す |
| Requirements | 2.1, 2.2, 3.1, 4.4, 7.4, 8.3, 10.4 |

**Dependencies**
- External: Open-Meteo Forecast / Marine — 非商用無料枠、約 600 回/分・10,000 回/日（P0）
- External: 気象庁潮位表テキスト — 年・地点ファイル（P0）
- Inbound: ConditionsService（P0）

```python
class SourceFetchError(Exception):
    kind: Literal["timeout", "rate_limited", "http_status", "network"]
    status_code: int | None

class OpenMeteoClient:
    def __init__(self, http: httpx.AsyncClient, settings: ConditionsSettings) -> None
    async def fetch_forecast(self, lat: float, lon: float, start: date, end: date) -> str
    async def fetch_marine(self, lat: float, lon: float, start: date, end: date) -> str

class JmaTideTableClient:
    def __init__(self, http: httpx.AsyncClient, settings: ConditionsSettings) -> None
    async def fetch_year(self, station_code: str, year: int) -> str | None   # 404 → None
```
- Forecast クエリ: `latitude, longitude, hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code, wind_speed_unit=ms, timezone=Asia/Tokyo, start_date, end_date`
- Marine クエリ: `latitude, longitude, hourly=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,swell_wave_period,sea_level_height_msl, timezone=Asia/Tokyo, start_date, end_date`
- 気象庁 URL: `{jma_tide_base_url}/{year}/{station_code}.txt`。本文は ASCII（不正バイトは置換）として復号
- ステータス: 200 → 本文。429 → `rate_limited`。気象庁の 404 → `None`。その他 → `http_status`。`httpx.TimeoutException` → `timeout`。`httpx.TransportError` → `network`
- タイムアウトは `httpx.Timeout(settings.http_timeout_s)`（接続〜読み取り全体で 10 秒以内）。リトライしない。`User-Agent` を付与
- クライアントはパースもキャッシュもしない。httpx クライアントは注入され、テストでは respx でモックする（10.4）

### 永続化

#### ConditionsCache
| Field | Detail |
|-------|--------|
| Intent | 生の応答本文を保存し、鮮度を判定する |
| Requirements | 7.1, 7.3, 7.4, 7.5, 7.6, 7.7 |

**Contracts**: Service [x] / State [x]

```python
@dataclass(frozen=True)
class ForecastCacheEntry:
    source: SourceKind                     # FORECAST or MARINE
    lat_key_e: int                         # round(lat × 10^decimals)
    lon_key_e: int
    window_start: date
    window_end: date
    fetched_at: datetime                   # aware（保存は UTC）
    body: str

@dataclass(frozen=True)
class TideTableCacheEntry:
    station_code: str
    year: int
    status: Literal["ok", "not_found"]
    fetched_at: datetime
    body: str | None                       # status="ok" のときのみ

class Freshness(StrEnum):
    FRESH = "fresh"; STALE_USABLE = "stale_usable"; UNUSABLE = "unusable"

class ConditionsCache:
    def __init__(self, session_factory: sessionmaker[Session]) -> None   # 起動フックが app.state.session_factory を渡す
    def get_forecast(self, source: SourceKind, lat_key_e: int, lon_key_e: int) -> ForecastCacheEntry | None
    def put_forecast(self, entry: ForecastCacheEntry) -> None           # 同一キーを上書き
    def get_tide_table(self, station_code: str, year: int) -> TideTableCacheEntry | None
    def put_tide_table(self, entry: TideTableCacheEntry) -> None        # 同一キーを上書き

def evaluate_freshness(entry: ForecastCacheEntry, now: datetime, start: date, end: date,
                       ttl: timedelta, max_stale: timedelta) -> Freshness
def tide_not_found_active(entry: TideTableCacheEntry, now: datetime, ttl: timedelta) -> bool
```
- `evaluate_freshness`: 窓が要求期間を包含しない → `UNUSABLE`。経過 ≤ TTL → `FRESH`。経過 ≤ TTL＋max_stale → `STALE_USABLE`。それ以外 → `UNUSABLE`
- `status="ok"` の潮位表は期限なしで再利用する（7.4）。`not_found` は `tide_not_found_ttl_hours` の間だけ有効（7.5）
- 通信失敗・タイムアウトは保存しない（否定キャッシュは 404 のみ）
- 同期セッションを使う。呼び出し側（Service）が `anyio.to_thread.run_sync` でスレッドに逃がす

### 組み立て・公開サービス

#### ConditionsAssembler
| Field | Detail |
|-------|--------|
| Intent | 各ソースのロード結果と算出値から `MarineConditions` を作る純粋関数 |
| Requirements | 1.1, 1.2, 2.1, 3.1, 3.2, 3.3, 6.5, 8.1, 8.4, 9.1, 10.3 |

```python
@dataclass(frozen=True)
class SourceLoad(Generic[T]):
    value: T | None                        # パース済み系列。欠損時 None
    fetched_at: datetime | None
    is_stale: bool
    message: str | None

def assemble(query: ConditionsQuery, dates: Sequence[date], now: datetime,
             forecast: SourceLoad[ForecastSeries], marine: SourceLoad[MarineSeries],
             tide: TideResolution, settings: ConditionsSettings) -> MarineConditions
```
- 期間の各日 0〜23 時の時刻を生成し、各系列を時刻で突き合わせる（系列にない時刻は `None`）
- 日別: `sun_times`、`moon_age_at_jst_noon`、`tide_phase_for_moon_age`、`tide.highs/lows` を詰める。算出は外部ソースの成否に依存しない（6.5）
- `marine_grid`: `marine.value` があれば `haversine_km(query.lat, query.lon, grid)`、`is_far = distance_km >= far_grid_threshold_km`
- `sources`: FORECAST / MARINE は `value` の有無で OK / MISSING。TIDE は `tide.state`
- `attributions`: `attributions_for(used)`

#### ConditionsService
| Field | Detail |
|-------|--------|
| Intent | 他領域から呼ばれる唯一の入口。入力検証・キャッシュ方針・並行取得を調停する |
| Requirements | 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 2.2, 7.1, 7.3, 7.4, 7.5, 7.6, 8.2, 8.4 |

**Dependencies**
- Inbound: spot-comparison（ServiceProvider 経由）（P0）
- Outbound: TideStationRegistry, ConditionsCache, OpenMeteoClient, JmaTideTableClient, ConditionsAssembler, TideResolver（P0）

**Contracts**: Service [x]

##### Service Interface
```python
class ConditionsService:
    def __init__(self, *, settings: ConditionsSettings, cache: ConditionsCache,
                 open_meteo: OpenMeteoClient, jma: JmaTideTableClient,
                 stations: TideStationRegistry,
                 clock: Callable[[], datetime] = now_jst) -> None   # now_jst は app.core.time から

    async def get_conditions(self, *, lat: float, lon: float,
                             start_date: date, end_date: date,
                             tide_station_code: str | None = None) -> MarineConditions
```
- Preconditions（違反時 `ConditionsQueryError`、外部呼び出しの前に判定）:
  - `start_date <= end_date`（`invalid_date_order`）
  - `today <= start_date` かつ `end_date <= today + 3 日`（`today` は `clock()` の Asia/Tokyo 日付）（`date_out_of_range`）
  - `is_within_japan_area(lat, lon)`（`app.core.geo` の範囲。`coordinate_out_of_range`）
  - `tide_station_code` は `None` または `app.core.geo.TIDE_STATION_CODE_PATTERN`（想定 `^[A-Z0-9]{2}$`）に一致（`invalid_station_code`）
- Postconditions: 外部ソースの失敗では例外を投げず、`MarineConditions` を返す。`sources` は常に 3 件
- 処理:
  1. 取得窓 = `today`〜`today + 3 日`、キャッシュキー = 丸め座標
  2. `stations.resolve(lat, lon, tide_station_code)`
  3. Forecast・Marine・潮位表の 3 ロードを並行実行（各ロードは例外を `SourceLoad` / `JmaTideLoad` に変換）
     - 予報ロード: `evaluate_freshness` が FRESH ならキャッシュ本文をパース。そうでなければ丸め座標・取得窓で取得 → パース成功時のみ保存。失敗時は STALE_USABLE のエントリがあれば `is_stale=True` で使う。なければ欠損
     - 潮位表ロード: 要求期間に含まれる年（1 つまたは 2 つ）ごとに、`ok` の保存があれば使い、`not_found` が有効なら `STATION_NOT_PUBLISHED`、なければ取得（404 は `not_found` を保存、成功は `ok` を保存）。パース失敗は `INVALID_FORMAT`、通信失敗は `FETCH_FAILED`
  4. `resolve_tide(...)` → `assemble(...)`
- Invariants: `app.spots` を参照しない。同一入力・同一保存状態・同一時計なら同じ結果

#### ServiceProvider
| Field | Detail |
|-------|--------|
| Intent | 本番用の依存を組み立てて FastAPI 依存として提供する |
| Requirements | 10.4 |

```python
# app/conditions/feature.py
import app.conditions.orm  # noqa: F401  キャッシュテーブルを Base に登録（init_db より前のインポートで create_all の対象になる）

async def init_conditions_service(app: FastAPI) -> None
    # init_db の後に呼ばれる。load_conditions_settings() → TideStationRegistry.from_csv(...)
    # → アプリ単位の httpx.AsyncClient(timeout=httpx.Timeout(settings.http_timeout_s), headers={"User-Agent": ...})
    # → ConditionsCache(app.state.session_factory) → OpenMeteoClient / JmaTideTableClient
    # → app.state.conditions_service = ConditionsService(...)、app.state.conditions_http_client = client
async def close_conditions_service(app: FastAPI) -> None
    # app.state.conditions_http_client を aclose() する（未作成なら何もしない）

CONDITIONS_FEATURE: Final[FeatureModule] = FeatureModule(
    name="conditions",
    startup_hooks=(init_conditions_service,),
    shutdown_hooks=(close_conditions_service,),
)   # routers / static_mounts / nav_items / attributions は既定の空（画面・ルーターを持たない）

# app/conditions/dependencies.py
def get_conditions_service(request: Request) -> ConditionsService
    # request.app.state.conditions_service を返す。app.dependency_overrides[get_conditions_service] で差し替え可能
```
- モジュール大域のシングルトンや共有クライアントは持たない。サービスと httpx クライアントはアプリ（`FastAPI` インスタンス）ごとに 1 つで、起動フックで作り終了フックで閉じる
- 設定値・地点マスタの不正は起動フックで例外になり、アプリ起動が失敗する（運用者の誤りを早期に検出）
- テストは `app.dependency_overrides`、または `ConditionsService` の直接生成で差し替える。フック自体のテストは、一時ファイル SQLite の `session_factory` を `app.state` に置いたテスト用 `FastAPI` で行う

**Implementation Notes**
- Integration: spot-comparison は `from app.conditions.service import ConditionsService` と `from app.conditions.dependencies import get_conditions_service`、DTO は `app.conditions.models` からだけインポートする。`DEFAULT_FEATURES` で conditions は comparison より前に並ぶため、comparison の起動フック時点で `app.state.conditions_service` は用意済みである
- Validation: 結合テストで respx により 3 ソースの成功・失敗・404・429・タイムアウト・形式不正の組み合わせを検証する
- Risks: `app.core` の名称（`FeatureModule`、`session_factory`、`TZDateTime`、`REQUIRED_ATTRIBUTIONS`、`app.core.geo`、`app.core.time`）が spot-registry の実装と異なる場合は、`feature` / `orm` / `cache` / `attribution` / `domain/geo` / `service` のインポートだけを合わせる（タスク 1.1 で照合する）

## Data Models

### Domain Model
- 値オブジェクト: `HourlyConditions`、`DailyConditions`、`TideExtreme`、`MarineGridPoint`、`TideInfo`、`SourceStatus`（すべて不変）
- 集約: `MarineConditions`（1 要求 = 1 集約。永続化しない）
- 規則: 潮位ソースは集約内で 1 つ。`tide_cm` と満干の基準面は `TideInfo.datum` に従う

### Physical Data Model（SQLite、`app.core` の Base に登録。日時列は `app.core.db.TZDateTime`）

**conditions_forecast_cache**

| Column | Type | Constraint | Note |
|--------|------|-----------|------|
| source | TEXT | PK | `forecast` / `marine` |
| lat_key_e | INTEGER | PK | 丸め緯度 × 10^decimals |
| lon_key_e | INTEGER | PK | 丸め経度 × 10^decimals |
| window_start | DATE | NOT NULL | 取得窓の開始日（JST） |
| window_end | DATE | NOT NULL | 取得窓の終了日（JST） |
| fetched_at | TZDateTime | NOT NULL | `TZDateTime` が UTC で保存し、読み出し時に aware に戻す |
| body | TEXT | NOT NULL | 応答 JSON 本文 |

**conditions_tide_table_cache**

| Column | Type | Constraint | Note |
|--------|------|-----------|------|
| station_code | TEXT | PK | 2 文字 |
| year | INTEGER | PK | 西暦 |
| status | TEXT | NOT NULL | `ok` / `not_found` |
| fetched_at | TZDateTime | NOT NULL | `TZDateTime`（UTC 保存・aware 復元） |
| body | TEXT | NULL | `ok` のときの本文 |

- 主キーで 1 キー 1 行。上書き（upsert）で更新する。外部キーは持たない（釣り場と独立）
- 容量: 予報 1 行 ≈ 数十 KB、地点数×2 行。潮位表 1 行 ≈ 50 KB、地点×年。少人数利用で問題にならない
- テーブル作成は spot-registry の `init_db`（`create_all`）に委ねる。`app.conditions.orm` は `app/main.py` が `feature.py` をインポートした時点で Base に登録される。マイグレーションツールは使わない

### Data Contracts & Integration
- spot-comparison への契約は `MarineConditions`（上記 DTO）。JSON 化が必要な場合は `model_dump(mode="json")`（時刻は `+09:00` 付き ISO 8601）
- 互換性方針は ConditionsModels に記載のとおり

## Error Handling

### Error Strategy
- **入力エラー**（呼び出し元の誤り）: `ConditionsQueryError` を即座に送出。外部呼び出しもキャッシュ参照もしない
- **外部ソースの障害**: 例外を外に出さない。ソース単位で `SourceLoad`（欠損 / 古い保存値）に変換し、`SourceStatus.message` に短い理由（例: `"timeout"`、`"rate_limited (429)"`、`"invalid format"`）を入れる
- **形式不正**: パーサーが `SourceFormatError` を送出 → 取得直後なら保存せず欠損扱い、保存済みなら使わず再取得
- **設定・マスタの不正**: 起動フック `init_conditions_service` で例外となり、アプリ起動を停止する（運用者の誤りを早期に検出）

| 事象 | ソース状態 | 値 | 備考 |
|------|-----------|----|------|
| タイムアウト（10 秒）/ 通信失敗 / 5xx | missing（許容期間内の保存値があれば ok＋is_stale） | None | 保存しない |
| 429 | 同上 | None | リトライしない |
| 気象庁 404 | tide: fallback または missing | 代替値 | `not_found` を 24 時間保存 |
| 形式不正 | missing / fallback | None | 保存しない |
| 地点が上限距離外 | tide: fallback または missing | 代替値 | `no_station_in_range` |

### Monitoring
- 標準 `logging`（ロガー名 `app.conditions`。ハンドラー・書式の設定は core の `configure_logging()` に任せ、本機能は設定しない）で、外部呼び出しごとに source・丸め座標・所要時間・結果種別を INFO、失敗を WARNING で記録する。座標以外の個人情報は扱わない

## Testing Strategy

### Unit Tests
- `parse_jma_tide_text`: 実データ断片で 24 時間値・満干（4 組未満の空き枠 `9999/999` を含む行）・負の潮位・空白埋めの YYMMDD を検証。136 文字未満の行と地点記号不一致で `SourceFormatError`（4.4, 4.6, 8.5）
- `tide_phase`: 国立天文台公表の朔（2026 年の数回分）に対し `previous_new_moon` の誤差が 10 分以内。月齢整数部 0〜29 の全値が潮回り対応表と一致（6.2, 6.3）
- `estimate_extremes` と `resolve_tide`: 全日揃い → JMA、1 日欠け → 期間全体が OPEN_METEO（混在しない）、両方なし → MISSING、推定満干の `estimated=True`（5.1〜5.5）
- `parse_forecast` / `parse_marine`: `null` → `None`、時刻が Asia/Tokyo aware、配列長不一致や `utc_offset_seconds` 相違で `SourceFormatError`、`sea_level_cm` の m→cm 換算（1.2, 2.3, 3.4, 5.1, 8.5）
- `evaluate_freshness` / `TideStationRegistry.resolve` / `sun_times` / `haversine_km`: TTL 境界、窓非包含、上書き地点のマスタ外、上限距離超過、日の出算出不能時の None（4.1〜4.3, 6.4, 7.1, 7.3, 7.6）

### Integration Tests（respx＋一時ファイル SQLite＋固定時計、anyio の pytest プラグイン）
- キャッシュ I/O は `anyio.to_thread.run_sync` で別スレッドから行うため、インメモリ SQLite（接続ごとに別 DB になる）は使わず、`tmp_path` 上の一時ファイル SQLite に `build_engine` / `build_session_factory` / `init_db` でテーブルを作る
- 正常系: 3 ソース成功で `hourly` が日数×24 行、`daily` が日数、`sources` 全 OK、出典に Open-Meteo と気象庁、`schema_version="1.0"`（1.1, 2.1, 3.1, 4.4, 9.1, 10.1, 10.3）
- キャッシュ: 2 回目の要求で外部呼び出し 0 回（respx の呼び出し回数）、TTL 経過後に再取得、潮位表は地点・年ごとに 1 回、404 後 24 時間は再要求しない、別プロセス相当（新しい Cache インスタンス）でも保存内容を再利用（2.2, 7.1〜7.5, 7.7）
- 劣化: Forecast タイムアウト時に波と潮汐は返り forecast が missing、許容期間内の保存値があれば `is_stale=True`、全ソース失敗でも日の出入り・潮回りあり（8.1〜8.4, 6.5）
- 年またぎ: 12/31〜1/1 の期間で 2 年分を取得。翌年 404 なら期間全体がフォールバックで理由 `station_not_published`（5.1〜5.3, 7.4）
- 入力検証: 過去日・4 日後・開始>終了・範囲外座標・不正コードで `ConditionsQueryError`、外部呼び出し 0 回（1.3〜1.6）
- 結線: テスト用 `FastAPI` で起動フックを実行すると `app.state.conditions_service` が設定されて `get_conditions_service` で解決でき、終了フックで httpx クライアントが閉じられ、`dependency_overrides` で差し替えられる（10.4）

### Contract Tests
- `MarineConditions` の JSON スキーマ（`model_json_schema()`）のスナップショットを保存し、意図しない形式変更を検出する（10.1, 10.2）
- `app/conditions` 配下に `app.spots` / `app.comparison` のインポートがないことを静的に検査する（1.7）

## Security Considerations
- 外部への送信は座標（約 1 km に丸め）と日付のみ。認証情報は扱わない
- 気象庁の地点コードは `app.core.geo.TIDE_STATION_CODE_PATTERN`（`^[A-Z0-9]{2}$` 相当）に一致するものに限定して URL に埋め込み、パス操作を防ぐ
- 外部応答は信頼しない入力として扱い、パーサーで型と長さを検証する

## Performance & Scalability
- キャッシュ命中時: 外部呼び出しなし、SQLite 読み出しとパースのみ（目安 50 ms 以内/地点）
- キャッシュ未命中時: 3 ソース並行で最大 10 秒（タイムアウト）
- 外部呼び出し量: 1 地点あたり 2 時間に Open-Meteo 2 回。10 地点・1 日中利用でも数百回/日で無料枠（10,000 回/日）に十分収まる
