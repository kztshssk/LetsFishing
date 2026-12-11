# Design Document: spot-comparison

## Overview
**Purpose**: 比較対象に指定された釣り場について、今日〜3 日後のうち選択した 1 日の条件を「釣り場（行）× 時間帯（列）」の一覧で表示し、各時間帯に参考スコアとその根拠（採点項目ごとの加点・減点）を併記する。波の予報地点が遠いこと、データの欠け・古さ、潮位の代替値、データの出典を画面に明示し、最終判断を利用者に委ねる。

**Users**: 釣行先を決める利用者（自分と少人数の仲間）が PC ブラウザで比較画面を見る。運用者は採点のしきい値・重みを設定ファイルで調整する。

**Impact**: 新しい機能パッケージ `app/comparison/` を追加し、spot-registry が用意した `FeatureModule` の仕組みで `app/main.py` の `DEFAULT_FEATURES` に登録する。上流（`app.spots`、`app.conditions`）のコードやテーブルは変更しない。比較画面は DB テーブルを持たない。

### Goals
- 比較対象の釣り場×時間帯の一覧と、日付・表示間隔・表示範囲の切り替え（要件 1〜3）
- 純粋関数のスコアリングエンジンと、加点・減点の内訳表示（要件 5〜7）
- 潮位ソース・基準面の区別、格子点警告、欠損・古いデータの明示、出典表示（要件 4、8、10）
- 設定ファイルによる採点パラメータの調整と起動時検証（要件 9）
- 枠の即時表示と、外部への負荷を抑えた並行取得（要件 11）

### Non-Goals
- 釣り場の編集、比較対象フラグの変更（spot-registry）
- 条件データの取得・正規化・キャッシュ、潮位ソースの選択（marine-conditions）
- 釣果に基づく採点、魚種別推奨、通知、スマホ最適化、設定の画面編集
- 潮位のグラフ表示（要件 4.4 / 4.5 を構造的に満たすため、グラフ自体を持たない）
- トップページ `/` のリダイレクト先の変更（spot-registry の `app_factory` の責務。必要になれば別途調整）

## Boundary Commitments

### This Spec Owns
- 比較画面（`/compare`）、一覧の部分 HTML（`/compare/grid`）、セル詳細の部分 HTML（`/compare/detail`）と、そのテンプレート・CSS・JS
- スコアリングエンジン（条件値＋釣り場属性＋採点設定 → スコアと根拠）。純粋関数
- 採点設定ファイルの形式・既定値・検証（`ComparisonConfig`、同梱 TOML、環境変数 `LETSFISHING_COMPARISON_CONFIG_PATH`）
- 表示用の派生値: 天気コードの日本語表示名、16 方位、風向と海側の方位の関係、潮の動き（上げ・下げ・満潮付近・干潮付近）、潮位代替理由・取得状態の日本語表示
- 複数釣り場の条件データ要求の並行数制御と、釣り場単位の失敗の隔離
- 比較画面に表示するデータの出典（`MarineConditions.attributions` の集約表示）
- ナビ項目「比較」（`FeatureModule.nav_items`）

### Out of Boundary
- 釣り場データの保存・検証・並び順（spot-registry。`list_comparison_targets` の順序をそのまま使う）
- 条件データの取得・キャッシュ・TTL・古いデータの判定・潮位ソースの選択・格子点距離と遠方判定（marine-conditions。比較側は返された値とフラグを表示・採点に使うだけ）
- 共通レイアウト、必須出典フッター（`app.core.layout.REQUIRED_ATTRIBUTIONS`: `osm` / `open_meteo` / `jma`）、404 画面、`/` のリダイレクト、ログ設定 `configure_logging()`（spot-registry の `app.core`）
- conditions のテーブル登録、`app.state.conditions_service` の生成、HTTP クライアントの生成・終了（marine-conditions の `CONDITIONS_FEATURE`、`app/conditions/feature.py`）
- 採点結果の保存（毎回算出する。テーブルを持たない）

### Allowed Dependencies
- `app.spots.service`: `list_comparison_targets(session)`, `get_spot(session, spot_id)` のみ
- `app.spots.models`: `SpotDTO`, `SpotType`
- `app.conditions.models`: `MarineConditions`, `HourlyConditions`, `DailyConditions`, `TideExtreme`, `MarineGridPoint`, `TideInfo`, `SourceStatus`, `SourceKind`, `SourceState`, `TideSource`, `TidePhase`, `TideFallbackReason`, `Attribution`, `TIDE_PHASE_LABELS_JA`, `ConditionsQueryError`
- `app.conditions.service.ConditionsService`（型のみ）、`app.conditions.dependencies.get_conditions_service`（FastAPI 依存。`get_conditions_service(request: Request)` は `request.app.state.conditions_service` を返す。比較側は `Depends` で使うだけで、テストは `dependency_overrides` で差し替える）
- `app.core`: `db.get_session`, `time.JST` / `now_jst`, `features.FeatureModule` / `StaticMount`（`StartupHook = Callable[[FastAPI], Awaitable[None] | None]`）, `layout.NavItem`, `templating.templates`
- 標準ライブラリ（`tomllib`, `asyncio`, `datetime`, `zoneinfo`, `math`, `logging`）、FastAPI、Pydantic v2、anyio、Jinja2、htmx 2.0.4（共通レイアウトで読み込み済み）
- **禁止**: `app.spots.orm` / `router` / `schemas`、`app.conditions` のうち公開モジュール（`models` / `service` / `dependencies`）以外のインポート（`orm` / `clients` / `cache` / `assembler` / `domain` / `parsing` / `settings` / `stations` / `attribution` / `feature` など。許可リスト方式で判定する）。`app.state.conditions_service` への直接アクセス（`get_conditions_service` 経由に限る）。外部 API（Open-Meteo、気象庁）への直接アクセス。`app.spots` / `app.conditions` から `app.comparison` への逆依存の追加

### Revalidation Triggers
- `ComparisonConfig` の TOML 形式（キー名・構造）の変更（運用者が持つ設定ファイルの更新が必要）
- `ScoreItemKey` の追加・削除、スコアの数値モデル（基準点＋合計を 0〜100 に収める）の変更（将来の釣果記録による採点補正）
- ルート `/compare`、クエリ引数名（`date`, `step`, `range`）の変更（共有済み URL が無効になる）
- 上流起因: `SpotDTO` / `SpotType`、`MarineConditions` 以下の DTO（`SCHEMA_VERSION` のメジャー版）、`get_conditions` の引数・期間規則、`FeatureModule` / `StartupHook` / `NavItem` の変更、`app.conditions.models` のモジュール名

## Architecture

### Existing Architecture Analysis
- spot-registry が `app/core`（DB・レイアウト・機能登録・テンプレート環境・時計・ログ設定）と `FeatureModule` 拡張点を提供する。機能は `app/<feature>/feature.py` で `FeatureModule` を定義し `DEFAULT_FEATURES` に追加する。`DEFAULT_FEATURES` の順序は spots → conditions → comparison
- 起動フックは `StartupHook = Callable[[FastAPI], Awaitable[None] | None]` でアプリを受け取る（セッションファクトリは `app.state.session_factory`）。終了フックは `FeatureModule.shutdown_hooks`（`ShutdownHook`）。比較側は終了フックを持たない
- 環境変数は `LETSFISHING_<FEATURE>_` 接頭辞に従う（比較側は `LETSFISHING_COMPARISON_CONFIG_PATH`）。ログ設定は core の `configure_logging()` が行い、比較側は `logging.getLogger("app.comparison")` を使うだけ
- spots の公開読み取りは同期 `Session`、conditions の公開サービスは `async`。両者を 1 つの `async` エンドポイントで扱い、spots の読み取りは `anyio.to_thread.run_sync` でスレッドに逃がす
- conditions のキャッシュは「丸め座標 × 取得窓（今日〜3 日後）」単位。比較側は要求期間を常に今日〜3 日後に固定し、キャッシュ命中を最大化する

### Architecture Pattern & Boundary Map
純粋関数のコア（設定・採点・表示モデル組み立て）と、薄い I/O 殻（取得の並行制御・ルーター・テンプレート）。

```mermaid
graph TB
    Browser --> Router
    subgraph comparison
        Router[ComparisonRouter] --> Query[ComparisonQuery]
        Router --> Fetcher[ConditionsFetcher]
        Router --> Builder[GridBuilder]
        Router --> Config[ComparisonConfig]
        Builder --> Scoring[ScoringEngine]
        Builder --> TideView[TideView]
        Builder --> Labels[Labels]
        Builder --> ViewModels[ViewModels]
        Scoring --> Config
        Feature[ComparisonFeature] --> Router
        Feature --> Config
    end
    Router --> SpotService[spots service]
    Fetcher --> CondService[conditions service]
    Builder --> CondModels[conditions models]
    Router --> Core[app core]
    Main[app main] --> Feature
```

**Architecture Integration**:
- Selected pattern: 機能パッケージ（feature-first）＋純粋コア／I/O 殻。steering の「ドメインロジックは純粋関数」に従う
- Domain/feature boundaries: 比較側は上流の DTO を読むだけで、上流の状態を変更しない。上流から比較側への依存はない
- Existing patterns preserved: `FeatureModule` 登録、`base.html` 継承、htmx による部分更新、単位付き名前、欠損 `None`、Asia/Tokyo aware datetime
- New components rationale: Components 表を参照。各コンポーネントは 1 つの判断規則または 1 つの I/O 境界に対応する
- Steering compliance: `comparison → spots / conditions` の一方向依存、テストは上流サービスをフェイクに差し替え、ネットワークに出ない

**Dependency Direction（パッケージ内）**:
`config` → `tide_view` → `scoring` → `labels` → `query` → `view_models` → `fetcher` → `grid_builder` → `router` → `feature`
- 左のモジュールは右のモジュールをインポートしない（例: `scoring` は `tide_view` の `ExtremePoint` / `ExtremeKind` を使い、`labels` は `scoring` の `WindRelation` と `tide_view` の `TideMovement` を使う。`grid_builder` は `fetcher` の `SpotFetchResult` を使う）
- `config` / `tide_view` / `scoring` / `labels` / `query` / `view_models` / `grid_builder` は I/O を持たない純粋モジュール（ファイル読み込みは `config.load_comparison_config` の 1 関数だけ）。`fetcher` は注入された `ConditionsProvider` 経由の非同期呼び出しだけを行い、HTTP・DB に直接触れない
- `app.spots.service` をインポートしてよいのは `router` だけ。`app.conditions.dependencies` をインポートしてよいのは `router` だけ

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Frontend | Jinja2 3.1 系、htmx 2.0.4（共通レイアウトで読み込み済み）、素の JS 1 ファイル | 枠・一覧・詳細の描画、部分更新、読み込み失敗時の表示 | グラフライブラリは使わない |
| Backend | Python 3.12+、FastAPI（`async` エンドポイント）、anyio | ルーティング、並行取得 | 新規依存なし |
| Config | `tomllib`（標準ライブラリ）＋ Pydantic v2 | 採点設定の読み込みと検証 | 追加依存なし |
| Data | なし（テーブルを持たない） | — | 条件データの保存は marine-conditions |
| Testing | pytest、anyio の pytest プラグイン（marine-conditions が導入）、FastAPI `TestClient` | 単体・結合 | 上流サービスはフェイク |

## File Structure Plan

### Directory Structure
```
app/comparison/
├── __init__.py
├── config.py                  # ComparisonConfig（Pydantic）、BandTable、load_comparison_config、get_comparison_config、ComparisonConfigError
├── data/
│   └── comparison_default.toml   # 同梱の既定設定（採点・表示・取得）。運用者向けコメント付き
├── labels.py                  # 天気コード表示名、16 方位、風向関係・取得状態・潮位代替理由・潮回りの日本語表示
├── tide_view.py               # ExtremeKind、ExtremePoint、TideMovement、extremes_from_daily、classify_tide_movement
├── scoring.py                 # スコアリングエンジン: WindRelation、ScoreItemKey、angular_difference_deg、classify_wind_relation、SpotProfile、HourInputs、ScoreItem、HourScore、score_hour
├── query.py                   # ComparisonQuery、parse_comparison_query、column_hours、date_options
├── view_models.py             # 画面用の不変データ（GridView、SpotRowView、CellView、DetailView ほか）
├── grid_builder.py            # MarineConditions＋SpotDTO＋設定 → SpotRowView / DetailView、出典の集約、最高スコアの強調
├── fetcher.py                 # ConditionsProvider（Protocol）、SpotFetchResult、fetch_conditions_for_spots（セマフォで並行数制御）
├── router.py                  # GET /compare、/compare/grid、/compare/detail。依存: get_session、get_conditions_service、get_comparison_config、get_clock
├── feature.py                 # COMPARISON_FEATURE（FeatureModule）、起動フック validate_config_on_startup
├── static/
│   ├── comparison.css         # 一覧・スコア帯・警告・詳細パネルのスタイル
│   └── comparison.js          # 読み込み失敗時のエラーと再読み込みボタン、選択セルの強調
└── templates/
    └── comparison/
        ├── page.html          # 枠: 参考値の注記、切り替え UI、一覧領域（読み込み中表示）、詳細パネル
        └── partials/
            ├── controls.html  # 日付タブ・表示間隔・表示範囲（page と grid の OOB 更新で共用）
            ├── grid.html      # 一覧: 無効指定の通知、非表示件数、空状態、表、出典
            ├── spot_row.html  # 1 釣り場の行（日別要約・潮位要約・警告・セル）
            └── detail.html    # セル詳細（全条件値、採点内訳、基準面、取得時刻）

tests/comparison/
├── conftest.py                # MarineConditions / SpotDTO のファクトリ、FakeConditionsProvider、固定時計、TestClient（依存差し替え）
├── test_config.py             # 既定ファイルの妥当性、不正値と項目名、環境変数パス
├── test_labels.py             # 天気コード 28 値、未知コード、16 方位の境界
├── test_tide_view.py          # 上げ・下げ・満潮付近・干潮付近、日付またぎ、満干なし
├── test_scoring.py            # 各採点項目、種別の重み、微風、欠損、算出不可、丸め、決定性
├── test_query.py              # 既定値、範囲外日付、不正値の置換、列の時刻
├── test_grid_builder.py       # 行の組み立て、潮位ソース表示、警告、最高スコア、出典集約、詳細
├── test_fetcher.py            # 並行数上限、順序保持、失敗の隔離、ConditionsQueryError
├── test_routes.py             # 画面・部分 HTML・詳細・404・空状態・上限・ナビ・フッター
├── test_flow.py               # 通しの流れ（FlowTests）: 枠→一覧→切り替え→詳細、読み取り専用、要求回数と期間
├── test_boundaries.py         # 禁止インポートとテンプレートのグラフ要素の静的検査（BoundaryTests）
└── e2e/
    └── test_comparison_ui.py  # 任意: Playwright による部分更新・詳細・失敗時表示
```

### Modified Files
- `app/main.py`（spot-registry が作成）— `from app.comparison.feature import COMPARISON_FEATURE` を追加し、`DEFAULT_FEATURES` の末尾（`SPOTS_FEATURE`、`CONDITIONS_FEATURE` の後）に `COMPARISON_FEATURE` を加える（spot-registry が定義した拡張手順どおり）

## System Flows

### 比較画面の表示（枠 → 一覧の遅延読み込み）
```mermaid
sequenceDiagram
    participant B as Browser
    participant R as ComparisonRouter
    participant S as SpotService
    participant F as ConditionsFetcher
    participant C as ConditionsService
    participant G as GridBuilder
    B->>R: GET compare with query
    R-->>B: page html with controls and loading grid
    B->>R: GET compare grid by htmx load
    R->>R: parse query with today
    R->>S: list comparison targets in thread
    S-->>R: SpotDTO list
    R->>F: fetch for visible spots today to today plus 3
    par up to max concurrent spots
        F->>C: get conditions per spot
        C-->>F: MarineConditions or error
    end
    F-->>R: SpotFetchResult list in spot order
    R->>G: build grid
    G-->>R: GridView
    R-->>B: grid html plus oob controls
```
- 枠（`/compare`）は spots も conditions も呼ばない（11.1）
- 切り替えリンクは `hx-get="/compare/grid?..."`、`hx-target="#comparison-grid"`、`hx-push-url="/compare?..."`。一覧の応答は `controls.html` を `hx-swap-oob` で同梱し、正規化後の選択状態を反映する（2.7）
- 要求期間は常に `today`〜`today + 3 日`。日付の切り替えは同じ窓の要求になり、conditions のキャッシュに命中する（11.3）
- `htmx:responseError` / `htmx:sendError` を受けたら `comparison.js` が一覧領域にエラーと再読み込みボタンを表示する（11.4）

### セル詳細
```mermaid
sequenceDiagram
    participant B as Browser
    participant R as ComparisonRouter
    participant S as SpotService
    participant C as ConditionsService
    participant G as GridBuilder
    B->>R: GET compare detail spot date hour
    R->>R: validate date and hour
    R->>S: get spot in thread
    alt spot missing
        R-->>B: 404 detail message
    else found
        R->>C: get conditions today to today plus 3
        R->>G: build detail
        R-->>B: detail html into detail panel
    end
```

### 1 時刻の採点
```mermaid
flowchart TD
    Start[HourInputs and SpotProfile] --> AllMissing{wind speed wave precipitation all missing}
    AllMissing -- yes --> NotComputable[score none with items listed]
    AllMissing -- no --> Items[evaluate seven items]
    Items --> Sum[base plus item points equals raw total]
    Sum --> Clamp[clamp to 0 to 100]
    Clamp --> Result[HourScore with items top plus top minus has missing clamped]
```

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1 | 比較対象を名前順で 1 行ずつ | ComparisonRouter, GridBuilder | `list_comparison_targets`, `build_spot_row` | 比較画面の表示 |
| 1.2 | 名前と種別 | GridBuilder, Templates | `SpotRowView.name/type_label` | — |
| 1.3 | 比較対象なしの表示 | ComparisonRouter, Templates | `GridView.rows == ()` → 空状態 | — |
| 1.4 | 表示上限と非表示件数 | ComparisonRouter, ComparisonConfig | `display.max_spots`, `GridView.hidden_spot_count` | 比較画面の表示 |
| 1.5 | ナビ項目 | ComparisonFeature | `NavItem("比較", "/compare", 20)` | — |
| 1.6 | 釣り場を変更しない | ComparisonRouter | GET のみ、読み取り関数のみ使用 | — |
| 2.1 | 今日〜3 日後、1 日ずつ | ComparisonQuery | `date_options`, `parse_comparison_query` | — |
| 2.2 | 既定は翌日 | ComparisonQuery | `parse_comparison_query` | — |
| 2.3 | 時刻順の列 | ComparisonQuery, Templates | `column_hours` | — |
| 2.4 | 表示間隔 1 / 3 時間 | ComparisonQuery | `ComparisonQuery.step` | — |
| 2.5 | 表示範囲 終日 / 日中 | ComparisonQuery | `ComparisonQuery.range` | — |
| 2.6 | 日中の時刻の設定 | ComparisonConfig | `display.daytime_start_hour/end_hour` | — |
| 2.7 | 部分更新と URL 反映 | ComparisonRouter, Templates | `hx-get`, `hx-push-url`, OOB `controls.html` | 比較画面の表示 |
| 2.8 | URL で状態を復元 | ComparisonRouter, ComparisonQuery | `GET /compare?date&step&range` | 比較画面の表示 |
| 2.9 | 不正指定は既定値＋通知 | ComparisonQuery, Templates | `ParsedQuery.invalid_fields` | — |
| 3.1 | セルの条件値 | GridBuilder, Labels, TideView | `CellView` | — |
| 3.2 | 風向と海側の関係 | ScoringEngine, Labels | `classify_wind_relation`, `WIND_RELATION_LABELS_JA` | — |
| 3.3 | 天気の日本語表示 | Labels | `weather_label` | — |
| 3.4 | 未知の天気コード | Labels | `weather_label` | — |
| 3.5 | 日の出入り・潮回り・満干 | GridBuilder | `DaySummaryView`, `TideSummaryView` | — |
| 3.6 | セル詳細 | ComparisonRouter, GridBuilder, Templates | `GET /compare/detail`, `build_detail` | セル詳細 |
| 3.7 | 欠損は「—」 | Templates, GridBuilder | `None` → `—` フィルター | — |
| 4.1 | 基準面の併記 | GridBuilder, Templates | `TideSummaryView.datum_label` | — |
| 4.2 | 気象庁値の表示方法 | TideView, GridBuilder | `classify_tide_movement`, 詳細の `tide_cm` | — |
| 4.3 | 代替値・理由・推定満干 | GridBuilder, Labels | `TideSummaryView.is_fallback/fallback_reason_label`, `ExtremeView.estimated` | — |
| 4.4 | 2 ソースを同じグラフに描かない | Templates | グラフを持たない | — |
| 4.5 | 釣り場をまたぐ潮位比較なし | Templates, ComparisonRouter | 潮位による並べ替え・グラフを持たない | — |
| 4.6 | 潮汐なし | GridBuilder | `TideSummaryView.available=False` | — |
| 5.1 | 0〜100 の整数スコア | ScoringEngine | `score_hour`, `HourScore` | 1 時刻の採点 |
| 5.2 | 風速 | ScoringEngine, ComparisonConfig | `scoring.wind_speed` | 1 時刻の採点 |
| 5.3 | 追い風加点・向かい風減点 | ScoringEngine | `classify_wind_relation` | 1 時刻の採点 |
| 5.4 | 種別ごとの重み | ScoringEngine, ComparisonConfig | `wind_relation.type_weights` | — |
| 5.5 | 微風は判定なし | ScoringEngine | `wind_relation.min_wind_ms` | — |
| 5.6 | 種別ごとの波高しきい値 | ScoringEngine, ComparisonConfig | `scoring.wave.<type>` | — |
| 5.7 | 降水 | ScoringEngine | `scoring.precipitation` | — |
| 5.8 | 満干の前後 | ScoringEngine | `scoring.tide_movement` | — |
| 5.9 | 潮回り | ScoringEngine | `scoring.tide_phase` | — |
| 5.10 | まずめ | ScoringEngine | `scoring.mazume` | — |
| 5.11 | 決定性 | ScoringEngine | 純粋関数 `score_hour` | — |
| 6.1 | 参考値の注記 | Templates | `page.html`, `detail.html` | — |
| 6.2 | 主な加点・減点項目 | ScoringEngine, GridBuilder | `HourScore.top_plus/top_minus` | — |
| 6.3 | 詳細の内訳 | GridBuilder, Templates | `DetailView.score.items` | セル詳細 |
| 6.4 | 合計の一致と丸めの表示 | ScoringEngine, Templates | `HourScore.raw_total/clamped` | — |
| 6.5 | 色と数値 | Templates, comparison.css | `ScoreBadgeView.band` と数値 | — |
| 6.6 | 最高スコアの強調 | GridBuilder | `ScoreBadgeView.is_best` | — |
| 7.1 | 欠損項目は 0 点「データなし」 | ScoringEngine | `ScoreItem.missing` | 1 時刻の採点 |
| 7.2 | 一部欠損の印 | ScoringEngine, Templates | `HourScore.has_missing` | — |
| 7.3 | 算出不可 | ScoringEngine | `HourScore.score is None` | 1 時刻の採点 |
| 7.4 | 釣り場単位の取得失敗 | ConditionsFetcher, GridBuilder | `SpotFetchResult.error_message`, `build_failed_row` | 比較画面の表示 |
| 8.1 | 遠方格子点の警告 | GridBuilder | `QualityNotice(kind="far_grid")` | — |
| 8.2 | 波高根拠への併記 | ScoringEngine | `HourInputs.far_grid_distance_km` | — |
| 8.3 | 欠損ソースの表示 | GridBuilder, Labels | `QualityNotice(kind="missing_source")` | — |
| 8.4 | 古いデータと取得時刻 | GridBuilder | `QualityNotice(kind="stale")` | — |
| 9.1 | 採点パラメータの読み込み | ComparisonConfig | `ScoringConfig` | — |
| 9.2 | 表示・取得パラメータ | ComparisonConfig | `DisplayConfig`, `FetchConfig` | — |
| 9.3 | 同梱の既定設定 | ComparisonConfig | `comparison_default.toml` | — |
| 9.4 | 不正設定は起動時エラー | ComparisonConfig, ComparisonFeature | `ComparisonConfigError`, `validate_config_on_startup` | — |
| 9.5 | 再起動で反映 | ComparisonConfig | `get_comparison_config`（プロセス内で 1 回読み込み） | — |
| 10.1 | 使用ソースの出典 | GridBuilder, Templates | `merge_attributions`, `GridView.attributions` | — |
| 10.2 | 必須出典を省略しない | Templates | `base.html` を継承（フッター） | — |
| 11.1 | 枠の即時表示と読み込み中 | ComparisonRouter, Templates | `GET /compare`（I/O なし）、`hx-trigger="load"`、`hx-indicator` | 比較画面の表示 |
| 11.2 | 並行数の上限 | ConditionsFetcher, ComparisonConfig | `fetch.max_concurrent_spots` | 比較画面の表示 |
| 11.3 | 1 表示 1 釣り場 1 要求 | ConditionsFetcher, ComparisonRouter | 固定窓 today〜today+3 | 比較画面の表示 |
| 11.4 | 読み込み失敗時の表示 | ComparisonScript, Templates | `htmx:responseError`, `htmx:sendError` | 比較画面の表示 |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies (P0/P1) | Contracts |
|-----------|--------------|--------|--------------|--------------------------|-----------|
| ComparisonConfig | 設定 | 採点・表示・取得の設定の読み込みと検証 | 1.4, 2.6, 9.1, 9.2, 9.3, 9.4, 9.5, 11.2 | Pydantic (P0), tomllib (P0) | Service, State |
| Labels | 純粋・表示 | 天気・方位・状態の日本語表示 | 3.1, 3.2, 3.3, 3.4, 4.3, 8.3 | conditions models (P0) | Service |
| TideView | 純粋・表示 | 満干から潮の動きを判定 | 3.1, 4.2 | — | Service |
| ScoringEngine | 純粋・ドメイン | 1 時刻のスコアと根拠 | 3.2, 5.1〜5.11, 6.2, 6.4, 7.1, 7.2, 7.3, 8.2 | ComparisonConfig (P0), SpotType (P0) | Service |
| ComparisonQuery | 純粋・入力 | クエリ引数の正規化と列の時刻 | 2.1, 2.2, 2.3, 2.4, 2.5, 2.8, 2.9 | ComparisonConfig (P0) | Service |
| ViewModels | 表示データ | テンプレートに渡す不変データ | 1.2, 3.1, 3.5, 4.1, 4.3, 6.5, 8.1〜8.4 | — | State |
| GridBuilder | 純粋・組み立て | DTO → 行・詳細・出典 | 1.1, 1.2, 3.1, 3.5, 3.6, 3.7, 4.1, 4.2, 4.3, 4.6, 6.2, 6.3, 6.6, 7.4, 8.1, 8.3, 8.4, 10.1 | ScoringEngine, TideView, Labels (P0) | Service |
| ConditionsFetcher | I/O 調停 | 並行数制御と失敗の隔離 | 7.4, 11.2, 11.3 | ConditionsService (P0) | Service |
| ComparisonRouter | HTTP | 枠・一覧・詳細のエンドポイント | 1.1, 1.3, 1.4, 1.6, 2.7, 2.8, 3.6, 4.5, 11.1, 11.3 | SpotService (P0), ConditionsFetcher (P0), GridBuilder (P0) | API |
| ComparisonFeature | 組み込み | FeatureModule と起動時検証 | 1.5, 9.4 | FeatureModule (P0) | State |
| Templates | 表示 | 枠・一覧・行・詳細の HTML | 1.2, 1.3, 2.7, 3.7, 4.4, 4.5, 6.1, 6.3, 6.4, 6.5, 10.1, 10.2, 11.1 | base.html (P0), htmx (P0) | — |
| ComparisonScript | ブラウザ | 読み込み失敗時の表示、選択セルの強調 | 11.4 | htmx イベント (P0) | — |

### 設定

#### ComparisonConfig

| Field | Detail |
|-------|--------|
| Intent | 運用者が編集する TOML ファイルを読み、検証済みの不変設定として提供する |
| Requirements | 1.4, 2.6, 9.1, 9.2, 9.3, 9.4, 9.5, 11.2 |

**Responsibilities & Constraints**
- 読み込み元: 環境変数 `LETSFISHING_COMPARISON_CONFIG_PATH` が設定されていればそのファイル、なければ同梱の `app/comparison/data/comparison_default.toml`（9.3）
- すべてのモデルは `ConfigDict(frozen=True, extra="forbid")`。未知のキーも不正として扱う
- 不正時は `ComparisonConfigError` を送出し、メッセージに不正な項目のパス（例: `scoring.wave.rocky.bands.1.upper`）と理由を列挙する（9.4）
- プロセス内で 1 回だけ読み込みキャッシュする。変更は再起動で反映（9.5）

**Dependencies**
- Inbound: ComparisonFeature — 起動時検証 (P0)、ComparisonRouter — 依存注入 (P0)、ScoringEngine / ComparisonQuery — 引数として受け取る (P0)
- External: `tomllib`、Pydantic v2 (P0)

**Contracts**: Service [x] / State [x]

##### State Management
```python
class Band(BaseModel):
    upper: float                 # この値以下なら points（単位は表ごと: m/s、m、mm）
    points: int = Field(ge=-50, le=50)

class BandTable(BaseModel):
    bands: tuple[Band, ...] = Field(min_length=1)   # upper は 0 以上で厳密に昇順（model_validator）
    above_points: int = Field(ge=-50, le=50)        # 最後の upper を超えたとき

    def points_for(self, value: float) -> tuple[int, Band | None]: ...  # 最初に value <= upper となる帯。なければ (above_points, None)

class WaveTables(BaseModel):
    breakwater: BandTable
    rocky: BandTable
    surf: BandTable
    def for_type(self, spot_type: SpotType) -> BandTable: ...

class TypeWeights(BaseModel):
    breakwater: float = Field(ge=0, le=5)
    rocky: float = Field(ge=0, le=5)
    surf: float = Field(ge=0, le=5)
    def for_type(self, spot_type: SpotType) -> float: ...

class WindRelationConfig(BaseModel):
    onshore_max_deg: float = Field(gt=0, lt=90)      # 角度差がこれ以下 → 向かい風
    offshore_min_deg: float = Field(gt=90, lt=180)   # 角度差がこれ以上 → 追い風
    min_wind_ms: float = Field(ge=0, le=10)          # これ未満は点を付けない
    onshore_points: int = Field(ge=-50, le=0)
    offshore_points: int = Field(ge=0, le=50)
    type_weights: TypeWeights

class WindowBonus(BaseModel):
    window_minutes: int = Field(ge=0, le=360)        # 前後の時間（両側）
    points: int = Field(ge=-50, le=50)

class TidePhasePoints(BaseModel):
    spring: int; middle: int; neap: int; long: int; young: int   # 各 -50〜50
    def for_phase(self, phase: TidePhase) -> int: ...

class ScoringConfig(BaseModel):
    base_points: int = Field(ge=0, le=100)
    wind_speed: BandTable
    wind_relation: WindRelationConfig
    wave: WaveTables
    precipitation: BandTable
    tide_movement: WindowBonus
    tide_phase: TidePhasePoints
    mazume: WindowBonus

class DisplayConfig(BaseModel):
    max_spots: int = Field(ge=1, le=50)
    daytime_start_hour: int = Field(ge=0, le=23)
    daytime_end_hour: int = Field(ge=0, le=23)      # start < end（model_validator）、両端を含む
    good_min_score: int = Field(ge=0, le=100)
    fair_min_score: int = Field(ge=0, le=100)       # fair_min_score < good_min_score
    near_extreme_minutes: int = Field(ge=0, le=180) # 「満潮付近 / 干潮付近」と表示する幅

class FetchConfig(BaseModel):
    max_concurrent_spots: int = Field(ge=1, le=10)

class ComparisonConfig(BaseModel):
    scoring: ScoringConfig
    display: DisplayConfig
    fetch: FetchConfig
```

##### Service Interface
```python
CONFIG_PATH_ENV: Final[str] = "LETSFISHING_COMPARISON_CONFIG_PATH"
DEFAULT_CONFIG_PATH: Final[Path]   # app/comparison/data/comparison_default.toml

class ComparisonConfigError(Exception):
    path: Path
    problems: tuple[str, ...]      # "scoring.wave.rocky.bands.1.upper: 昇順になっていません" など

def load_comparison_config(path: Path) -> ComparisonConfig      # raises ComparisonConfigError（ファイルなし・TOML 構文エラー・検証エラー）
def resolve_config_path(env: Mapping[str, str]) -> Path
def get_comparison_config() -> ComparisonConfig                  # FastAPI 依存。os.environ から解決し、プロセス内でキャッシュ
```

**既定値（`comparison_default.toml`）**

| キー | 既定 |
|------|------|
| `scoring.base_points` | 50 |
| `scoring.wind_speed`（m/s） | ≤2.0: +10、≤4.0: +5、≤6.0: 0、≤8.0: −10、超過: −25 |
| `scoring.wind_relation` | `onshore_max_deg=45`、`offshore_min_deg=135`、`min_wind_ms=2.0`、`onshore_points=-10`、`offshore_points=5`、重み 堤防 1.0 / 磯 1.5 / サーフ 1.5 |
| `scoring.wave.breakwater`（m） | ≤0.5: +10、≤1.0: +5、≤1.5: −5、超過: −20 |
| `scoring.wave.rocky`（m） | ≤0.5: +10、≤1.0: 0、≤1.5: −15、超過: −30 |
| `scoring.wave.surf`（m） | ≤0.5: +5、≤1.0: +5、≤1.5: −10、超過: −25 |
| `scoring.precipitation`（mm/h） | ≤0.0: 0、≤1.0: −5、≤3.0: −10、超過: −20 |
| `scoring.tide_movement` | `window_minutes=120`、`points=8` |
| `scoring.tide_phase` | 大潮 +5、中潮 +3、小潮 0、長潮 −3、若潮 −2 |
| `scoring.mazume` | `window_minutes=60`、`points=10` |
| `display` | `max_spots=15`、`daytime_start_hour=4`、`daytime_end_hour=19`、`good_min_score=70`、`fair_min_score=40`、`near_extreme_minutes=30` |
| `fetch.max_concurrent_spots` | 4 |

**Implementation Notes**
- Integration: `ValidationError.errors()` の `loc` を `.` 連結して項目パスにする。TOML 構文エラーは `tomllib.TOMLDecodeError` の行・列を含める
- Validation: 既定ファイルがそのまま検証を通ることをテストで保証する
- Risks: 部分上書きは非対応。運用者は既定ファイルを複製して編集する（ファイル冒頭のコメントで案内）

### 純粋ロジック

#### ScoringEngine

| Field | Detail |
|-------|--------|
| Intent | 1 釣り場・1 時刻の条件値と釣り場属性から、スコアと採点項目ごとの根拠を算出する |
| Requirements | 3.2, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 6.2, 6.4, 7.1, 7.2, 7.3, 8.2 |

**Responsibilities & Constraints**
- I/O・時計・乱数を持たない純粋関数。同じ入力と設定から同じ結果（5.11）
- `MarineConditions` に直接依存しない。入力は GridBuilder が抽出した `HourInputs`
- 採点項目は 7 種で固定（`ScoreItemKey` の宣言順が表示順と同点時の優先順）
- 点の丸めは half-up（`math.floor(x + 0.5)`）。重みを掛けるのは風向関係の項目だけ

**Dependencies**
- Inbound: GridBuilder (P0)
- Outbound: ComparisonConfig（`ScoringConfig`）(P0)、`SpotType`、`TidePhase`（列挙のみ）(P0)

**Contracts**: Service [x]

##### Service Interface
```python
class WindRelation(StrEnum):
    ONSHORE = "onshore"      # 向かい風（海から陸へ）
    OFFSHORE = "offshore"    # 追い風（陸から海へ）
    CROSS = "cross"          # 横風

# ExtremeKind / ExtremePoint は tide_view で定義し、scoring がインポートする

class ScoreItemKey(StrEnum):
    WIND_SPEED = "wind_speed"          # 風速
    WIND_RELATION = "wind_relation"    # 風向き
    WAVE = "wave"                      # 波高
    PRECIPITATION = "precipitation"    # 降水
    TIDE_MOVEMENT = "tide_movement"    # 潮の動き
    TIDE_PHASE = "tide_phase"          # 潮回り
    MAZUME = "mazume"                  # まずめ

def angular_difference_deg(a_deg: float, b_deg: float) -> float          # 0〜180
def classify_wind_relation(wind_from_deg: float, sea_bearing_deg: int,
                           cfg: WindRelationConfig) -> WindRelation

@dataclass(frozen=True)
class SpotProfile:
    spot_type: SpotType
    sea_bearing_deg: int

@dataclass(frozen=True)
class HourInputs:
    time: datetime                               # Asia/Tokyo aware
    wind_speed_ms: float | None
    wind_direction_deg: float | None
    precipitation_mm: float | None
    wave_height_m: float | None
    far_grid_distance_km: float | None           # 遠方警告の対象のときだけ距離、それ以外 None
    tide_extremes: tuple[ExtremePoint, ...] | None   # 取得窓全体の満干（時刻昇順）。潮汐データなしは None
    tide_phase: TidePhase | None                 # その時刻の日付の潮回り
    sunrise: datetime | None
    sunset: datetime | None

@dataclass(frozen=True)
class ScoreItem:
    key: ScoreItemKey
    label_ja: str                 # "風速" など
    points: int                   # 欠損時 0
    value_text: str | None        # 判定に使った値（例: "6.2 m/s 南西"）。欠損時 None
    explanation: str              # 例: "向かい風 6.2 m/s（磯 ×1.5）"、欠損時 "データなし"
    missing: bool

@dataclass(frozen=True)
class HourScore:
    score: int | None             # 0〜100。算出不可は None（7.3）
    base_points: int
    raw_total: int | None         # base_points + Σ points（範囲に収める前）
    clamped: bool                 # raw_total が 0〜100 の外だった
    items: tuple[ScoreItem, ...]  # ScoreItemKey の宣言順、常に 7 件
    has_missing: bool             # 1 件以上 missing（7.2）
    top_plus: ScoreItem | None    # points > 0 の最大（同点は宣言順で先）
    top_minus: ScoreItem | None   # points < 0 の最小（同点は宣言順で先）

def score_hour(inputs: HourInputs, spot: SpotProfile, cfg: ScoringConfig) -> HourScore
```

**採点規則**

| 項目 | 欠損の条件 | 点 | 説明文の例 |
|------|-----------|----|-----------|
| 風速 | `wind_speed_ms is None` | `cfg.wind_speed.points_for(v)` | 「風速 3.1 m/s」 |
| 風向き | 風速または風向が `None` | 風速 < `min_wind_ms` → 0。向かい風 → `onshore_points × 重み`、追い風 → `offshore_points × 重み`、横風 → 0（half-up で整数化） | 「向かい風 6.2 m/s（磯 ×1.5）」「微風 1.4 m/s のため判定なし」 |
| 波高 | `wave_height_m is None` | `cfg.wave.for_type(type).points_for(v)` | 「波高 1.2 m（磯の基準）」＋遠方時「予報地点が 8.3 km 沖合」（8.2） |
| 降水 | `precipitation_mm is None` | `cfg.precipitation.points_for(v)` | 「降水 0.5 mm」 |
| 潮の動き | `tide_extremes is None` | いずれかの満干から `window_minutes` 以内 → `points`、それ以外 → 0 | 「満潮 06:12 の前後 2 時間（推定）」 |
| 潮回り | `tide_phase is None` | `cfg.tide_phase.for_phase(p)` | 「大潮」 |
| まずめ | `sunrise` と `sunset` がともに `None` | 日の出または日の入りから `window_minutes` 以内 → `points`、それ以外 → 0 | 「朝まずめ（日の出 06:31）」 |

- 算出不可（7.3）: 風速・波高・降水がすべて `None` のとき `score=None`、`raw_total=None`、`clamped=False`。`items` は欠損として 7 件すべて返す（詳細で理由を示せる）
- 0〜100 への収め方: `score = min(100, max(0, raw_total))`、`clamped = score != raw_total`（6.4）
- 方位の分類: `d = angular_difference_deg(wind_from, sea_bearing)`。`d <= onshore_max_deg` → ONSHORE、`d >= offshore_min_deg` → OFFSHORE、それ以外 → CROSS（5.3）

#### TideView

| Field | Detail |
|-------|--------|
| Intent | 満干の時刻列から、ある時刻の潮の動きを相対的に判定する（ソース・基準面に依存しない） |
| Requirements | 3.1, 4.2 |

```python
class ExtremeKind(StrEnum):
    HIGH = "high"
    LOW = "low"

class TideMovement(StrEnum):
    RISING = "rising"          # 上げ
    FALLING = "falling"        # 下げ
    NEAR_HIGH = "near_high"    # 満潮付近
    NEAR_LOW = "near_low"      # 干潮付近

@dataclass(frozen=True)
class ExtremePoint:
    time: datetime
    kind: ExtremeKind
    tide_cm: float
    estimated: bool

def extremes_from_daily(daily: Sequence[DailyConditions]) -> tuple[ExtremePoint, ...]   # 全日の満干を時刻昇順に統合
def classify_tide_movement(at: datetime, extremes: Sequence[ExtremePoint],
                           near_minutes: int) -> TideMovement | None
```
- 規則: `near_minutes` 以内に満潮 → NEAR_HIGH、干潮 → NEAR_LOW（両方なら近い方）。それ以外は直前の満干が干潮 → RISING、満潮 → FALLING。直前がなければ直後の満干が満潮 → RISING、干潮 → FALLING。満干が空 → `None`
- 取得窓全体の満干を使うので、日付をまたぐ時刻も判定できる

#### Labels

| Field | Detail |
|-------|--------|
| Intent | コード値・数値を日本語の表示文字列に変換する |
| Requirements | 3.1, 3.2, 3.3, 3.4, 4.3, 8.3 |

```python
WEATHER_CODE_LABELS_JA: Final[Mapping[int, str]]
# 0 快晴 / 1 晴れ / 2 晴れ時々曇り / 3 曇り / 45 霧 / 48 着氷性の霧 / 51 弱い霧雨 / 53 霧雨 / 55 強い霧雨 /
# 56 弱い着氷性の霧雨 / 57 強い着氷性の霧雨 / 61 弱い雨 / 63 雨 / 65 強い雨 / 66 弱い着氷性の雨 / 67 強い着氷性の雨 /
# 71 弱い雪 / 73 雪 / 75 強い雪 / 77 霧雪 / 80 弱いにわか雨 / 81 にわか雨 / 82 激しいにわか雨 /
# 85 弱いにわか雪 / 86 強いにわか雪 / 95 雷雨 / 96 雷雨（弱いひょう） / 99 雷雨（強いひょう）

def weather_label(code: int | None) -> str | None        # 表にないコードは "天気コード 42" の形（3.4）、None は None
def compass16_ja(deg: float | None) -> str | None        # 北, 北北東, …, 北北西。index = floor((deg mod 360 + 11.25) / 22.5) mod 16
WIND_RELATION_LABELS_JA: Final[Mapping[WindRelation, str]]   # 向かい風 / 追い風 / 横風
TIDE_MOVEMENT_LABELS_JA: Final[Mapping[TideMovement, str]]   # 上げ / 下げ / 満潮付近 / 干潮付近
SOURCE_KIND_LABELS_JA: Final[Mapping[SourceKind, str]]       # 気象（風・降水・天気） / 波 / 潮汐
TIDE_SOURCE_LABELS_JA: Final[Mapping[TideSource, str]]       # 気象庁潮位表 / 代替値（Open-Meteo 海面高度）
TIDE_FALLBACK_REASON_LABELS_JA: Final[Mapping[TideFallbackReason, str]]
# no_station_in_range 近くに潮位表の観測地点がありません / station_not_published 観測地点の潮位表が公開されていません /
# fetch_failed 潮位表を取得できませんでした / invalid_format 潮位表の形式を読み取れませんでした / dates_not_covered 潮位表に対象日が含まれていません
```
- 潮回りの表示名は上流の `TIDE_PHASE_LABELS_JA` を使う（重複定義しない）

#### ComparisonQuery

| Field | Detail |
|-------|--------|
| Intent | URL のクエリ引数を検証・正規化し、表示する日付と列の時刻を決める |
| Requirements | 2.1, 2.2, 2.3, 2.4, 2.5, 2.8, 2.9 |

```python
RangeKey = Literal["all", "day"]          # 終日 / 日中
StepHours = Literal[1, 3]

@dataclass(frozen=True)
class ComparisonQuery:
    date: date
    step: StepHours
    range: RangeKey

@dataclass(frozen=True)
class ParsedQuery:
    query: ComparisonQuery
    invalid_fields: tuple[Literal["date", "step", "range"], ...]   # 既定値に置き換えた項目（2.9）

@dataclass(frozen=True)
class DateOption:
    date: date
    label: str                # "12/9（水）"
    relative_label: str       # "今日" / "明日" / "2日後" / "3日後"

DEFAULT_STEP: Final[StepHours] = 3
DEFAULT_RANGE: Final[RangeKey] = "day"

def date_options(today: date) -> tuple[DateOption, ...]          # today〜today+3 の 4 件（2.1）
def parse_comparison_query(raw: Mapping[str, str], today: date) -> ParsedQuery
def column_hours(query: ComparisonQuery, display: DisplayConfig) -> tuple[int, ...]
def to_query_string(query: ComparisonQuery) -> str               # "date=2026-12-09&step=3&range=day"
```
- 引数: `date`（`YYYY-MM-DD`）、`step`（`1` / `3`）、`range`（`all` / `day`）。未指定は既定値（日付は `today + 1 日`、2.2）で、`invalid_fields` には含めない
- 範囲外の日付・形式不正・未知の値は既定値に置き換え `invalid_fields` に記録する
- `column_hours`: 終日 = 0〜23、日中 = `daytime_start_hour`〜`daytime_end_hour`（両端を含む）。開始時刻から `step` 刻み（例: 日中 4〜19、3 時間 → 4, 7, 10, 13, 16, 19）

### 組み立て

#### ViewModels

| Field | Detail |
|-------|--------|
| Intent | テンプレートに渡す不変の表示データ。テンプレートは計算しない |
| Requirements | 1.2, 3.1, 3.5, 4.1, 4.3, 6.5, 8.1, 8.2, 8.3, 8.4 |

```python
ScoreBand = Literal["good", "fair", "poor", "none"]

@dataclass(frozen=True)
class ScoreBadgeView:
    score: int | None
    band: ScoreBand                        # score >= good_min → good、>= fair_min → fair、それ以外 poor、None → none
    has_missing: bool
    top_plus_label: str | None             # 例: "まずめ +10"
    top_minus_label: str | None            # 例: "波高 −15"
    is_best: bool                          # 行内で最高（6.6）

@dataclass(frozen=True)
class CellView:
    hour: int
    wind_speed_ms: float | None
    wind_gust_ms: float | None
    wind_direction_label: str | None       # 16 方位
    wind_relation_label: str | None        # 向かい風 / 追い風 / 横風（風向欠損時 None）
    weather_label: str | None
    precipitation_mm: float | None
    wave_height_m: float | None
    tide_movement_label: str | None
    badge: ScoreBadgeView

@dataclass(frozen=True)
class ExtremeView:
    time_label: str                        # "06:12"
    tide_cm: int
    estimated: bool

@dataclass(frozen=True)
class TideSummaryView:
    available: bool                        # False → 「データなし」（4.6）
    source_label: str | None               # 気象庁潮位表 / 代替値（Open-Meteo 海面高度）
    datum_label: str | None                # 潮位表基準面 / 平均海面（4.1）
    is_fallback: bool
    fallback_reason_label: str | None      # 4.3
    station_label: str | None              # 例: "東京（TK、自動選択 3.2 km）"
    highs: tuple[ExtremeView, ...]         # 選択日のみ
    lows: tuple[ExtremeView, ...]

@dataclass(frozen=True)
class DaySummaryView:
    sunrise_label: str | None              # "06:31"
    sunset_label: str | None
    tide_phase_label: str | None           # 大潮 など

NoticeKind = Literal["far_grid", "missing_source", "stale", "tide_fallback"]

@dataclass(frozen=True)
class QualityNotice:
    kind: NoticeKind
    message: str
    # far_grid: "波の値は約 8.3 km 沖合の予報地点のもの（沖合の状況）"
    # missing_source: "取得できなかったデータ: 波"
    # stale: "古いデータを表示中（気象: 12/8 09:10 取得）"
    # tide_fallback: "潮位は代替値（平均海面基準）: 近くに潮位表の観測地点がありません"

@dataclass(frozen=True)
class SpotRowView:
    spot_id: int
    name: str
    type_label: str
    failed: bool
    failure_message: str | None            # 7.4
    day: DaySummaryView | None             # failed のとき None
    tide: TideSummaryView | None
    notices: tuple[QualityNotice, ...]
    cells: tuple[CellView, ...]            # 列の時刻順。failed のとき空

@dataclass(frozen=True)
class GridView:
    query: ComparisonQuery
    query_string: str
    date_options: tuple[DateOption, ...]
    columns: tuple[int, ...]
    rows: tuple[SpotRowView, ...]
    hidden_spot_count: int                 # 1.4
    invalid_fields: tuple[str, ...]        # 2.9
    attributions: tuple[Attribution, ...]  # 10.1
    generated_at: datetime

@dataclass(frozen=True)
class ConditionLine:
    label: str                             # "うねり波高" など
    value_text: str                        # 欠損は "—"

@dataclass(frozen=True)
class DetailView:
    spot_name: str
    type_label: str
    time_label: str                        # "12/9（水）06:00"
    conditions: tuple[ConditionLine, ...]  # 風速・風向・関係・突風・天気・降水・波高・波周期・波向・うねり波高・周期・波向・潮位（基準面付き）・潮の動き・潮回り・日の出・日の入り
    score: HourScore
    band: ScoreBand
    notices: tuple[QualityNotice, ...]
    fetched_at_label: str | None           # 気象・波の取得時刻
```

#### GridBuilder

| Field | Detail |
|-------|--------|
| Intent | 上流 DTO・設定・クエリから行・詳細・出典を組み立てる純粋関数群 |
| Requirements | 1.1, 1.2, 3.1, 3.5, 3.6, 3.7, 4.1, 4.2, 4.3, 4.6, 6.2, 6.3, 6.6, 7.4, 8.1, 8.3, 8.4, 10.1 |

**Responsibilities & Constraints**
- `MarineConditions.hourly` を時刻で索引し、列の時刻（選択日の `hour` 時、Asia/Tokyo）の行を取り出す。行がない・値が `None` はそのまま `None`（3.7）
- `HourInputs.tide_extremes` は `tide.source is None` のとき `None`、それ以外は `extremes_from_daily(daily)`（取得窓全体）
- `HourInputs.far_grid_distance_km` は `marine_grid is not None and marine_grid.is_far` のとき `distance_km`
- 潮位の値（`tide_cm`）は詳細でのみ表示し、必ず `tide.datum_label_ja` を併記する。代替値のときは推定満干に「推定」を付ける（4.1, 4.3）
- 行の警告（8.1, 8.3, 8.4、4.3）は `marine_grid.is_far`、`sources[].state == MISSING`、`sources[].is_stale`、`tide.source == OPEN_METEO` から作る。表示順は far_grid → missing_source → stale → tide_fallback
- 最高スコアの強調: 行内で `score` が最大のセル（同点は早い時刻）だけ `is_best=True`。全セル算出不可なら強調なし（6.6）
- 出典: 成功した全釣り場の `attributions` を `provider` で重複排除し、`open_meteo` → `jma` の順で返す（10.1）

**Dependencies**
- Inbound: ComparisonRouter (P0)
- Outbound: ScoringEngine, TideView, Labels, ComparisonQuery, ViewModels (P0)、conditions models / spots models（型）(P0)

**Contracts**: Service [x]

##### Service Interface
```python
def build_spot_row(spot: SpotDTO, conditions: MarineConditions, query: ComparisonQuery,
                   columns: Sequence[int], cfg: ComparisonConfig) -> SpotRowView
def build_failed_row(spot: SpotDTO, message: str) -> SpotRowView
def merge_attributions(conditions_list: Sequence[MarineConditions]) -> tuple[Attribution, ...]
def build_grid(parsed: ParsedQuery, today: date, results: Sequence[SpotFetchResult],
               hidden_spot_count: int, cfg: ComparisonConfig, now: datetime) -> GridView
def build_detail(spot: SpotDTO, conditions: MarineConditions, at: datetime,
                 cfg: ComparisonConfig) -> DetailView
```
- Preconditions: `conditions` は `get_conditions(start=today, end=today+3)` の結果。`at` は選択日の毎正時（Asia/Tokyo aware）
- Postconditions: `build_spot_row` の `cells` は `columns` と同じ数・順序。`build_grid` の `rows` は `results` と同じ順序（1.1）

### I/O 調停

#### ConditionsFetcher

| Field | Detail |
|-------|--------|
| Intent | 複数釣り場の条件データを並行数の上限付きで要求し、釣り場単位で失敗を隔離する |
| Requirements | 7.4, 11.2, 11.3 |

**Responsibilities & Constraints**
- `asyncio.Semaphore(max_concurrent_spots)` で同時に `get_conditions` を実行する釣り場数を制限する（11.2）
- 1 釣り場につき 1 回だけ `get_conditions(lat, lon, start_date=today, end_date=today+3, tide_station_code=spot.tide_station_override)` を呼ぶ。リトライしない（11.3）
- `ConditionsQueryError` と想定外の例外は捕捉して `SpotFetchResult.error_message` に変換し、他の釣り場に波及させない（7.4）。想定外の例外は `logging`（ロガー `app.comparison`）で WARNING 記録
- 結果は入力の釣り場の順序を保つ

**Dependencies**
- Inbound: ComparisonRouter (P0)
- Outbound: `ConditionsService.get_conditions`（`ConditionsProvider` として受け取る）(P0)
- External: Open-Meteo のレート制限（約 600 回/分）は conditions のキャッシュと本コンポーネントの並行数上限・表示上限で守る (P1)

**Contracts**: Service [x]

##### Service Interface
```python
class ConditionsProvider(Protocol):
    async def get_conditions(self, *, lat: float, lon: float, start_date: date, end_date: date,
                             tide_station_code: str | None = None) -> MarineConditions: ...

@dataclass(frozen=True)
class SpotFetchResult:
    spot: SpotDTO
    conditions: MarineConditions | None
    error_message: str | None          # conditions が None のとき必ず設定

FETCH_FAILED_MESSAGE: Final[str] = "条件データを取得できませんでした。時間をおいて再読み込みしてください"

async def fetch_conditions_for_spots(provider: ConditionsProvider, spots: Sequence[SpotDTO],
                                     today: date, max_concurrent: int) -> list[SpotFetchResult]
```
- `ConditionsService` は構造的に `ConditionsProvider` を満たす。テストはフェイクを渡す

### HTTP

#### ComparisonRouter

| Field | Detail |
|-------|--------|
| Intent | 比較画面の枠・一覧・詳細を返す読み取り専用のエンドポイント |
| Requirements | 1.1, 1.3, 1.4, 1.6, 2.7, 2.8, 3.6, 4.5, 11.1, 11.3 |

**Responsibilities & Constraints**
- すべて GET。釣り場や設定を変更する経路を持たない（1.6）。潮位で並べ替える引数を持たない（4.5）
- 「今日」は要求ごとに `clock()` の Asia/Tokyo 日付から求める。比較側の `get_clock` も conditions の時計も既定は `app.core.time.now_jst`
- 日付境界の既知の挙動: 午前 0 時をまたいで、比較側で求めた「今日」と conditions の呼び出し時点の「今日」が異なると、conditions は期間外として `ConditionsQueryError(code="date_out_of_range")` を返しうる。この場合はその釣り場の失敗行（`FETCH_FAILED_MESSAGE`）として表示し、再読み込みで解消する。特別な再試行や時計の受け渡しはしない（7.4）
- spots の同期読み取りは `anyio.to_thread.run_sync` で実行する
- 表示上限: `list_comparison_targets` の先頭 `max_spots` 件だけ取得対象にし、残りを `hidden_spot_count` とする（1.4）

**Dependencies**
- Inbound: Browser（htmx）(P0)
- Outbound: `list_comparison_targets` / `get_spot` (P0)、ConditionsFetcher (P0)、GridBuilder (P0)、`templates` (P0)
- 依存注入: `get_session`、`get_conditions_service`、`get_comparison_config`、`get_clock`（既定 `app.core.time.now_jst`。テストでは固定時計に差し替え、実際の `ConditionsService` を使う場合はその時計も同じ固定時計にそろえる）

**Contracts**: API [x]

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | /compare | `date?`, `step?`, `range?` | 200 `comparison/page.html`（枠・切り替え・一覧領域は `hx-get="/compare/grid?<正規化済みクエリ>" hx-trigger="load"`） | — |
| GET | /compare/grid | `date?`, `step?`, `range?` | 200 `comparison/partials/grid.html`（＋ OOB `controls.html`） | 500 部分 HTML（spots の読み取り失敗） |
| GET | /compare/detail | `spot_id: int`, `date`, `hour: 0〜23` | 200 `comparison/partials/detail.html` | 404 釣り場なし、422 日付範囲外・`hour` 不正（いずれも詳細パネル用の部分 HTML） |

- `/compare` は spots も conditions も呼ばず、`parse_comparison_query` と `date_options` だけで枠を描く（11.1）
- `/compare/grid` の処理: クエリ解析 → 比較対象の取得 → 上限適用 → `fetch_conditions_for_spots` → `build_grid` → 描画
- `/compare/detail` は対象の 1 釣り場について同じ窓で `get_conditions` を呼ぶ（キャッシュ命中）。比較対象フラグが外れた釣り場でも読み取りは許可する
- 一覧が空（比較対象 0 件）の場合、conditions を呼ばずに空状態を返す（1.3）

#### ComparisonFeature（summary）
- `COMPARISON_FEATURE = FeatureModule(name="comparison", routers=(router,), static_mounts=(StaticMount("/static/comparison", <comparison/static>, "comparison-static"),), nav_items=(NavItem("比較", "/compare", 20),), startup_hooks=(validate_config_on_startup,))`（`shutdown_hooks` は既定の空）
- `def validate_config_on_startup(app: FastAPI) -> None` は `get_comparison_config()` を呼ぶだけ（`app` は使わない）。`ComparisonConfigError` はそのまま送出し、lifespan の開始を失敗させる（9.4）
- 追加の出典は登録しない（必須 3 件 `osm` / `open_meteo` / `jma` はコアが `app.core.layout.REQUIRED_ATTRIBUTIONS` から常にフッターに表示する）

### 表示

#### Templates（summary）
- `page.html`: `base.html` を継承。`head_extra` で `comparison.css` / `comparison.js` を読み込む。「スコアは条件から機械的に算出した参考値です。根拠を確認し、最終判断はご自身で行ってください」の注記（6.1）、`controls.html`、`#comparison-grid`（読み込み中表示 `hx-indicator`）、`#comparison-detail`（詳細パネル）
- `controls.html`: 日付タブ（`DateOption`）、表示間隔（1 時間 / 3 時間）、表示範囲（終日 / 日中）。各リンクは `href="/compare?..."`（JS なしでも動く）＋ `hx-get="/compare/grid?..." hx-target="#comparison-grid" hx-push-url="/compare?..."`。一覧応答では `hx-swap-oob="true"` で差し替える
- `grid.html`: 無効指定の通知（2.9）、非表示件数（1.4）、空状態と `/spots` へのリンク（1.3）、表（見出し行に列の時刻）、表の下に「この表のデータ出典」（10.1）
- `spot_row.html`: 先頭セルに名前・種別・日の出入り・潮回り・満干（推定印）・潮位のソースと基準面・警告。各時刻セルにスコア数値＋帯の色＋一部欠損の印（7.2）＋主な加点・減点項目（6.2）＋風・天気・降水・波高・潮の動き。セルは `hx-get="/compare/detail?..." hx-target="#comparison-detail"` のボタン
- `detail.html`: 条件値の一覧、採点内訳の表（項目・値・点・説明）、「基準点 50 ＋ 合計 = raw_total」、範囲に収めたときの注記（6.4）、算出不可の理由、注記「参考値」
- 欠損値は共通の Jinja マクロ（`fmt(value, unit)`）で「—」にする（3.7）。スコアは常に数値と帯の色を併記（6.5）。潮位のグラフは描かない（4.4）

#### ComparisonScript（summary）
- `htmx:responseError` / `htmx:sendError` の対象が `#comparison-grid` のとき、領域に「一覧を読み込めませんでした」と再読み込みボタン（同じ `hx-get` を再発行）を表示する（11.4）
- 選択中のセルに `aria-pressed="true"` とクラスを付ける

## Data Models

### Domain Model
- 値オブジェクト: `HourInputs`、`ScoreItem`、`HourScore`、`ExtremePoint`、`ComparisonQuery`、各 View（すべて不変）
- 集約・永続データ: なし。比較結果は要求ごとに上流 DTO から算出し、保存しない
- 不変条件:
  - `HourScore.items` は常に 7 件。`score is not None` なら `raw_total == base_points + Σ items.points` かつ `score == clamp(raw_total, 0, 100)`
  - 1 釣り場の潮位表示は、その釣り場の `MarineConditions.tide` の単一ソース・単一基準面に従う。異なる釣り場の潮位値を 1 つの図や順位にまとめない

### Data Contracts & Integration
- 上流から受け取る: `SpotDTO`（spot-registry）、`MarineConditions`（marine-conditions、`SCHEMA_VERSION` 1.x）
- 下流（将来の釣果記録による採点補正）へ: `score_hour` と `ScoringConfig` が拡張点。採点項目の追加は `ScoreItemKey` の追加として扱う（Revalidation Triggers）
- 設定ファイル: TOML（UTF-8）。構造は `ComparisonConfig` に一致

## Error Handling

### Error Strategy
- **設定の誤り（運用者）**: 起動時に `ComparisonConfigError` で停止し、項目パスと理由を示す（fail fast）
- **URL の誤り（利用者）**: 一覧は既定値に置き換えて表示し通知（2.9）。詳細は 422 の部分 HTML
- **上流の条件データ障害**: conditions は外部障害を例外にせず `sources` で返すため、比較側は警告と「データなし」で表現する。例外（`ConditionsQueryError`、想定外）は釣り場単位の失敗行にする（7.4）
- **spots の読み取り失敗（DB 障害）**: `/compare/grid` は 500 の部分 HTML を返し、`comparison.js` が再読み込みボタンを表示する（11.4）

### Error Categories and Responses

| 事象 | 応答 | 画面 |
|------|------|------|
| クエリ値が不正・範囲外 | 200（既定値で表示） | 「指定された日付（または表示設定）が無効だったため既定の表示にしています」 |
| 比較対象 0 件 | 200 | 空状態＋釣り場一覧へのリンク |
| 1 釣り場の取得で例外 | 200（その行だけ失敗） | 行に `FETCH_FAILED_MESSAGE` |
| 午前 0 時をまたいだ要求で conditions が `date_out_of_range` | 200（該当行だけ失敗） | 行に `FETCH_FAILED_MESSAGE`。再読み込みで解消 |
| ソース欠損・古いデータ・代替潮位・遠方格子点 | 200 | 行の警告、値は「—」、根拠は「データなし」 |
| 詳細の釣り場なし | 404 部分 HTML | 「釣り場が見つかりません」 |
| 詳細の日付・時刻不正 | 422 部分 HTML | 「指定された日時は表示できません」 |
| spots の読み取り失敗 | 500 部分 HTML | 「一覧を読み込めませんでした」＋再読み込み |
| 通信断（htmx sendError） | — | 同上（JS） |
| 設定ファイル不正 | 起動失敗 | ログに項目パス |

### Monitoring
- ロガー `app.comparison`: 一覧の生成ごとに釣り場数・失敗数・所要時間を INFO、釣り場単位の想定外例外を WARNING（スタックトレース付き）

## Testing Strategy

### Unit Tests
- `scoring.score_hour`: 風速帯の境界（2.0 / 2.01 m/s）、向かい風・追い風・横風の境界角（45° / 135°、359°と 1°の差が 2°）、種別の重み（磯 ×1.5 で −10 → −15）、微風で 0 点（5.5）、波高の種別しきい値（同じ 1.2 m で堤防 −5・磯 −15）、降水、満干から 120 分以内／外、潮回り 5 種、朝・夕まずめ、欠損項目が 0 点「データなし」で `has_missing`、風速・波・降水すべて欠損で算出不可、`raw_total` が 100 超・0 未満で `clamped`、同一入力で同一結果、遠方格子点の説明文（5.1〜5.11, 6.2, 6.4, 7.1〜7.3, 8.2）
- `config.load_comparison_config`: 同梱既定ファイルが通る、帯の非昇順・未知キー・型誤り・範囲外・`onshore_max_deg >= offshore_min_deg` 相当・`daytime_start_hour >= daytime_end_hour`・`fair_min_score >= good_min_score` で `ComparisonConfigError` とその項目パス、TOML 構文エラー、`LETSFISHING_COMPARISON_CONFIG_PATH` の優先（9.1〜9.4）
- `tide_view.classify_tide_movement`: 満潮 30 分以内で満潮付近、干潮後で上げ、満潮後で下げ、日付をまたぐ直前の満干、満干なしで `None`（3.1, 4.2）
- `labels`: 天気コード 28 値、未知コード 42 → 「天気コード 42」、`None`、16 方位の境界（11.25°、348.75°、360°）（3.3, 3.4）
- `query`: 未指定で翌日・3 時間・日中、今日・3 日後は有効、昨日・4 日後・`2026-13-01`・`step=2`・`range=night` は既定値と `invalid_fields`、`column_hours` の終日／日中×1／3 時間（2.1〜2.5, 2.9）

### Integration Tests（純粋組み立て＋フェイク上流）
- 非同期テスト（`fetch_conditions_for_spots` など）は anyio の pytest プラグイン（`@pytest.mark.anyio`）で実行する
- `grid_builder.build_spot_row`: 気象庁潮位で基準面「潮位表基準面」・推定印なし、代替潮位で「平均海面」・理由・推定印・tide_fallback 警告、潮汐なしで「データなし」、遠方格子点の警告と距離、MARINE 欠損で missing_source、`is_stale` で取得時刻付きの stale、セル数と順序、最高スコアの強調（同点は早い時刻）（3.1, 3.5, 4.1〜4.3, 4.6, 6.6, 8.1〜8.4）
- `merge_attributions`: 2 釣り場（片方は気象庁なし）で Open-Meteo・気象庁が 1 件ずつ、全失敗で空（10.1）
- `fetch_conditions_for_spots`: 同時実行数がフェイク内のカウンターで上限 4 を超えない、結果が入力順、1 件が `ConditionsQueryError`（`date_out_of_range` を含む）・1 件が `RuntimeError` でも他は成功、各釣り場 1 回だけ・期間が today〜today+3・`tide_station_code` が上書きコード（7.4, 11.2, 11.3）

### HTTP Tests（TestClient、tmp_path の一時ファイル SQLite、`dependency_overrides` で `get_conditions_service` / `get_clock` / `get_comparison_config` を差し替え。フェイク条件データの「今日」と比較側の固定時計をそろえる）
- `GET /compare`: 200、フェイク上流の呼び出し 0 回、参考値の注記、切り替え UI、`hx-get` に正規化済みクエリ、ナビに「比較」、フッターに必須出典 3 件（1.5, 6.1, 10.2, 11.1）
- `GET /compare/grid`: 比較対象のみ名前順で行、種別表示、0 件で空状態とリンク、上限超過で非表示件数、不正クエリで通知、OOB の `controls.html`、出典欄、比較対象外の釣り場が出ない（1.1〜1.4, 2.7〜2.9, 10.1）
- `GET /compare/detail`: 採点内訳 7 行と合計式、潮位に基準面、存在しない `spot_id` で 404、`hour=24`・範囲外日付で 422（3.6, 6.3, 6.4）
- 読み取り専用: 比較画面の操作後に `list_spots` の内容が不変、`/compare*` に GET 以外のルートがない（1.6）
- 起動: 不正な設定ファイルを `LETSFISHING_COMPARISON_CONFIG_PATH` で指定すると `TestClient` の起動（lifespan）が `ComparisonConfigError` で失敗（9.4, 9.5）

### Static / Boundary Tests
- `app/comparison` 配下が禁止モジュール（`app.spots.orm` / `router` / `schemas`、`app.conditions` 配下は `models` / `service` / `dependencies` 以外すべて。許可リスト方式で判定する）と `httpx` をインポートしていないことを AST で検査する
- テンプレートに潮位のグラフ要素（`<svg>`、`<canvas>`）がないことを検査する（4.4, 4.5）

### E2E（任意、pytest-playwright）
- 日付タブのクリックで URL が `/compare?date=...` に変わり、ページ全体の再読み込みなしで一覧が差し替わる。セルのクリックで詳細パネルが開く。一覧要求を失敗させると再読み込みボタンが出る（2.7, 3.6, 11.4）

## Security Considerations
- 認証なし（steering の前提）。比較画面は読み取り専用で、状態を変更する HTTP メソッドを持たない
- クエリ引数は型・範囲を検証してから使う。`spot_id` は整数のみ。テンプレートは Jinja2 の自動エスケープ（釣り場名・メモ由来の文字列を含む）
- 外部 API へは直接アクセスしない（conditions 経由）

## Performance & Scalability
- `/compare`（枠）: DB・外部アクセスなし。目安 100 ms 以内
- `/compare/grid`: 全釣り場がキャッシュ命中なら釣り場あたり約 50 ms（conditions の目安）×並行 4 で、表示上限 15 件でも目安 1 秒以内。キャッシュ未命中時は conditions のタイムアウト（10 秒）×（15 / 4）回が上限の目安で、読み込み中表示で待たせる
- 外部呼び出し量: 1 釣り場あたり 2 時間に Open-Meteo 2 回（conditions のキャッシュ）。表示上限 15 件 × 並行 4 で瞬間的な要求は最大 8 本程度、600 回/分の上限に十分収まる
- 採点: 15 釣り場 × 24 時刻 × 7 項目の純粋計算で無視できる量
