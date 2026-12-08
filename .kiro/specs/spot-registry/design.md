# Design Document: spot-registry

## Overview
**Purpose**: 本機能は、自分と少人数の釣り仲間に、比較の起点となる「候補釣り場」の共有リストを提供する。PC ブラウザで地図をクリックして釣り場を登録・編集・削除し、同じサーバーにアクセスする全員が同じ一覧を見る。

**Users**: 釣行先を検討する利用者が、釣り場の登録・整理と、比較対象の選択に使う。後続機能（marine-conditions、spot-comparison）の開発者は、本機能の公開サービスから釣り場データを読み取る。

**Impact**: コードのない新規プロジェクトに、FastAPI アプリの骨格、SQLite の初期化、共通レイアウト（ヘッダー・出典フッター）、機能モジュールの登録の仕組みを最初に導入する。後続機能はこの土台に自分のテーブル・画面・出典を追加する。

### Goals
- 釣り場の CRUD と、地図による位置・海側の方位の入力（要件 1〜6）
- 他機能が釣り場を DTO として読み取れる安定した公開サービス（要件 7）
- 全機能が共有するアプリ基盤と、後続機能のための明示的な拡張点（要件 8）

### Non-Goals
- 気象・潮汐の取得、観測地点マスタ、最寄り観測地点の選択（marine-conditions）
- スコア算出・比較画面（spot-comparison）
- 認証・権限、写真、釣果、釣り場の自動列挙
- スキーマのマイグレーション基盤（列変更が必要になった時点で検討）

## Boundary Commitments

### This Spec Owns
- **釣り場データ**: 釣り場エンティティ（`spots` テーブル）とその唯一の書き込み経路。名前の一意性、座標範囲、方位、観測地点コードの形式の検証ルール
- **釣り場 UI**: 一覧（表＋地図）、新規登録・編集フォーム、比較対象フラグの切り替え、削除。地図での位置指定・方位指定の JS
- **公開サービス契約**: `app.spots.service` の読み取り関数と、`SpotDTO` / `SpotType`（`app.spots.models`）
- **アプリ共通基盤（`app/core`）**: 設定（環境変数接頭辞の規約を含む）、ロギング設定 `configure_logging`、DB エンジン・セッション・共通 `Base`・`TZDateTime`・`init_db`、Asia/Tokyo の時刻ユーティリティ（全機能が使う唯一の時計 `now_jst()`）、日本周辺の地理定数（`app/core/geo.py`）、共通レイアウト（ヘッダー・ナビ・出典フッター・404）、テンプレート環境、`FeatureModule` による機能登録の仕組み（起動・終了フック）、アプリファクトリ `create_app`
- **必須出典の表示と出典定義の唯一の正本**: OSM / Open-Meteo / 気象庁の3件を常に表示するフッター。出典の文言・URL・ライセンス表記は `app/core/layout.py` の `REQUIRED_ATTRIBUTIONS`（キー `osm` / `open_meteo` / `jma`）だけで定義する
- **`pyproject.toml`**: 本 spec が作成する。後続 spec は依存の追加のみ行う（例: marine-conditions は httpx を実行時依存へ移し、astral・respx を追加し、anyio の pytest プラグインを使う）

### Out of Boundary
- 潮位観測地点コードの存在確認・最寄り地点の自動選択・存在しないコードの扱い（marine-conditions）
- 外部 API（Open-Meteo、気象庁）へのアクセス、キャッシュテーブル（marine-conditions）
- 比較・採点・比較画面、比較画面のナビ項目（spot-comparison）
- 他機能のテーブル定義・ルーター・テンプレートの中身（各機能が自分の `FeatureModule` で登録する）

### Allowed Dependencies
- `app.spots` → `app.core` のみ。`app.conditions` / `app.comparison` を import しない
- `app.core` は機能パッケージを import しない（例外は composition root の `app/main.py` が `feature.py` を import することだけ）
- 他機能 → `app.core`（`db`、`time`、`geo`、`layout`、`features`、`templating`、`config` など）は自由に import してよい。例: marine-conditions は `REQUIRED_ATTRIBUTIONS` から自分の出典定数を組み立て、`app.core.geo` の範囲・コード形式を検証に使う
- 他機能 → `app.spots.service`（読み取り関数）と `app.spots.models`（DTO・列挙型）のみ。`app.spots.orm` / `router` / `schemas` は非公開
- 外部: FastAPI、SQLAlchemy 2.x、Pydantic v2、pydantic-settings、Jinja2、python-multipart、ブラウザで読み込む Leaflet 1.9.4 / htmx 2.0.4 / OSM タイル

### Revalidation Triggers
- `SpotDTO` のフィールド追加・名前変更・型変更、`SpotType` の値の追加・変更（spot-comparison、marine-conditions）
- 公開サービス関数のシグネチャ変更、並び順（名前順）の変更
- `tide_station_override` の形式ルール（英数字2文字）の変更、`app/core/geo.py` の定数（`JAPAN_LAT_RANGE` / `JAPAN_LON_RANGE` / `TIDE_STATION_CODE_PATTERN`）の名前・値の変更（marine-conditions）
- `FeatureModule` のフィールド、`StartupHook` / `ShutdownHook` のシグネチャ、lifespan でのフックの実行順序・失敗時の扱い、`create_app` / `init_db` / `get_session` / `session_scope` / `Base` / `TZDateTime` の契約変更（全機能）
- `REQUIRED_ATTRIBUTIONS` のキー（`osm` / `open_meteo` / `jma`）・文言の変更（marine-conditions が出典定数の組み立てに使う）
- `app.core.time` の `JST` / `now_jst()`、`configure_logging()` の対象ロガー、環境変数接頭辞の規約（`LETSFISHING_` / `LETSFISHING_<FEATURE>_`）の変更（全機能）
- トップページ `/` のリダイレクト先の変更（spot-comparison が比較画面をトップにしたい場合は本 spec の `app/main.py` 変更として調整する）
- スキーマ作成方式の変更（`create_all` → マイグレーションツール）

## Architecture

### Architecture Pattern & Boundary Map
機能パッケージ（feature-first）＋薄いレイヤー（router → service → ORM）。composition root の `app/main.py` が各機能の `FeatureModule` をアプリに組み込む。

```mermaid
graph TB
    Browser --> Router
    Browser --> OsmTiles
    subgraph spots
        Router[spots router] --> Schemas[spots schemas]
        Router --> Service[spots service]
        Service --> Models[spots models DTO]
        Service --> Orm[spots orm]
        SpotsFeature[spots feature] --> Router
    end
    subgraph core
        AppFactory[create_app] --> Layout[layout registry]
        AppFactory --> Db[db]
        AppFactory --> Templating[templating]
        Orm --> Db
        Router --> Templating
    end
    Main[app main] --> AppFactory
    Main --> SpotsFeature
    Comparison[comparison future] --> Service
    Conditions[conditions future] --> Db
```

**Architecture Integration**:
- Selected pattern: 機能パッケージ＋薄いレイヤー。釣り場は単一集約で CRUD 中心のため、リポジトリ層は設けず service が `Session` を直接使う
- Domain boundaries: 書き込みは `app.spots.service` 経由のみ。他機能へは DTO だけを返す
- New components rationale: core の各コンポーネントは後続機能が共有する土台。`FeatureModule` は並行実装時に共通コードの編集を1行に限定するため
- Steering compliance: 単位付き命名（`sea_bearing_deg`）、Asia/Tokyo aware datetime（`TZDateTime`）、境界で DTO、`comparison → spots/conditions` の一方向依存

**Dependency direction（違反はレビューでエラー扱い）**:
`core.config` → `core.logging_config` → `core.time` → `core.geo` → `core.db` → `core.layout` → `core.features` → `core.templating` → `core.app_factory` → `spots.models` → `spots.orm` → `spots.schemas` → `spots.service` → `spots.router` → `spots.feature` → `app.main`。各モジュールは左側のモジュールだけを import する。

### Technology Stack

| Layer | Choice / Version | Role in Feature | Notes |
|-------|------------------|-----------------|-------|
| Frontend | Jinja2 3.1 系、htmx 2.0.4、Leaflet 1.9.4（unpkg、SRI 付き） | サーバー描画、部分更新、地図 | ビルド工程なし |
| Map tiles | OSM 標準タイル `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | 地図背景 | 先読み・オフライン保存プラグインは使わない |
| Backend | Python 3.12+、FastAPI（0.115 以上）、uvicorn、python-multipart | HTTP、フォーム受信 | 同期エンドポイント |
| Validation / Config | Pydantic v2、pydantic-settings 2.x | 入力検証、DTO、設定 | |
| Data | SQLite（ファイル）、SQLAlchemy `>=2.0,<2.2`（同期） | 永続化 | 採用理由は「Key Decision: ORM」 |
| Dev | uv、pytest、httpx（TestClient）、ruff。任意: pytest-playwright | テスト・Lint | `pyproject.toml` は本 spec が作成。後続 spec が依存を追加する（marine-conditions: httpx を実行時依存へ移動、astral・respx を追加、anyio の pytest プラグインを利用） |

**Key Decision: ORM は SQLAlchemy 2.x**（SQLModel 不採用）。理由: (1) 境界では ORM エンティティを渡さず Pydantic DTO を返す方針で、SQLModel の「テーブル＝スキーマ」一体化の利点が生きない。(2) 基盤として `TypeDecorator`（TZDateTime）や接続イベント（`PRAGMA foreign_keys`）を直接使う。(3) 共通 `Base.metadata` に複数機能のテーブルを集約できる。トレードオフは ORM クラスと DTO の二重定義（変換関数1つで吸収）。詳細は `research.md`。

## File Structure Plan

### Directory Structure
```
pyproject.toml                    # uv プロジェクト定義、依存、ruff/pytest 設定（本 spec が作成、後続 spec は依存を追加のみ）
.gitignore                        # data/、.venv/ など
data/                             # 実行時に作成（SQLite ファイル。リポジトリ管理外）
app/
├── __init__.py
├── main.py                       # composition root: DEFAULT_FEATURES（spots, conditions, comparison の順）と app = create_app()
├── core/
│   ├── __init__.py
│   ├── config.py                 # Settings（pydantic-settings、環境変数 LETSFISHING_*）
│   ├── logging_config.py         # configure_logging()（app.* ロガーを INFO で stderr へ）
│   ├── time.py                   # JST 定数、now_jst()、ensure_aware()（全機能共通の唯一の時計）
│   ├── geo.py                    # JAPAN_LAT_RANGE、JAPAN_LON_RANGE、TIDE_STATION_CODE_PATTERN（全機能共通）
│   ├── db.py                     # Base、TZDateTime、build_engine、init_db、get_session、session_scope
│   ├── layout.py                 # NavItem、AttributionEntry、REQUIRED_ATTRIBUTIONS（出典の正本）、LayoutContext
│   ├── features.py               # FeatureModule、StaticMount、StartupHook、ShutdownHook
│   ├── templating.py             # templates（Jinja2Templates、app/*/templates を探索）
│   ├── app_factory.py            # create_app(settings, features)、lifespan（起動・終了フック）、404 ハンドラ、/ のリダイレクト
│   ├── static/
│   │   └── app.css               # 共通スタイル
│   └── templates/
│       ├── base.html             # 共通レイアウト（head ブロック、ヘッダー、ナビ、main、フッター）
│       ├── partials/
│       │   └── footer.html       # 出典フッター
│       └── errors/
│           └── not_found.html    # 404 画面
└── spots/
    ├── __init__.py
    ├── models.py                 # 公開: SpotType、SpotDTO
    ├── orm.py                    # 非公開: SpotRecord（spots テーブル）
    ├── schemas.py                # 非公開: SpotInput、検証定数、parse_spot_form、FormErrors
    ├── service.py                # 公開: 読み取り関数。内部 UI 用: 書き込み関数、例外
    ├── router.py                 # 非公開: HTML / htmx エンドポイント
    ├── feature.py                # SPOTS_FEATURE（FeatureModule）。orm を import してテーブル登録
    ├── static/
    │   └── spot_map.js           # Leaflet 初期化、マーカー、方位矢印、computeBearingDeg
    └── templates/
        └── spots/
            ├── list.html         # 一覧（表＋地図、空状態、notice 表示）
            ├── form.html         # 新規・編集共通フォーム（地図、方位ヘルプ、エラー表示）
            └── partials/
                └── spot_row.html # 一覧の1行（比較対象フラグ切り替えで差し替え）
tests/
├── conftest.py                   # tmp_path の SQLite ファイルで create_app、TestClient、session フィクスチャ
├── core/
│   ├── test_config_time.py       # 環境変数接頭辞、now_jst、ensure_aware、geo 定数
│   ├── test_db.py                # TZDateTime、init_db、session_scope
│   ├── test_layout.py            # 出典のマージと重複排除、必須出典のキー
│   └── test_app_factory.py       # フッター、404、/ リダイレクト、機能登録、起動・終了フック、ロギング設定、再起動後の保持
├── spots/
│   ├── test_schemas.py           # 検証ルール
│   ├── test_service.py           # CRUD、一意性、並び順、DTO 変換、読み取り専用
│   └── test_routes.py            # 画面・フォーム・htmx の振る舞い
└── e2e/
    └── test_spot_map.py          # 任意: Playwright で地図操作（クリック、ドラッグ、方位）
```

### Modified Files
- なし（新規プロジェクト）。実装完了後、`tech.md` の Database 行を「SQLAlchemy 2.x（同期）」に同期する（ドキュメント更新はタスク外）

## System Flows

### 釣り場の登録・編集（フォーム送信）
```mermaid
sequenceDiagram
    participant B as Browser
    participant R as SpotsRouter
    participant S as SpotSchemas
    participant V as SpotService
    participant D as SQLite
    B->>R: POST spots form
    R->>S: parse_spot_form
    alt 検証エラー
        S-->>R: FormErrors
        R-->>B: 422 form.html 入力値とエラーを保持
    else 検証成功
        S-->>R: SpotInput
        R->>V: create_spot or update_spot
        V->>D: 名前重複確認と INSERT or UPDATE
        alt 重複
            V-->>R: DuplicateSpotNameError
            R-->>B: 422 form.html 名前欄エラー
        else 対象なし
            V-->>R: SpotNotFoundError
            R-->>B: 404 not_found
        else DB 障害
            V-->>R: SQLAlchemyError
            R-->>B: 500 form.html 保存失敗メッセージ
        else 成功
            V-->>R: SpotDTO
            R-->>B: 303 redirect spots
        end
    end
```
- フォーム送信は通常の HTML フォーム（htmx 不要）。ブラウザが無効な JS でもサーバー検証は機能する
- 削除と比較対象フラグ切り替えだけ htmx を使う。削除は `hx-confirm` で確認し、成功・対象なしのいずれも `HX-Redirect: /spots?notice=deleted|not_found` で一覧を再読込する（地図からも除かれる）

### アプリ起動
```mermaid
sequenceDiagram
    participant M as AppMain
    participant F as CreateApp
    participant D as Db
    M->>F: create_app settings DEFAULT_FEATURES
    F->>F: configure_logging
    F->>F: 各 FeatureModule の router static nav attribution を登録
    F->>D: lifespan 開始時 init_db
    D->>D: data ディレクトリ作成と create_all
    F->>F: 各 FeatureModule の startup_hooks を機能順に実行 app を渡す
    Note over F: アプリ稼働中
    F->>F: lifespan 終了時 shutdown_hooks を機能の逆順に実行
```
- `feature.py` の import 時点で各機能の ORM が `Base.metadata` に登録済みなので、`init_db` は1回の `create_all` で全機能のテーブルを作る
- 起動フックが例外を送出した場合は起動を失敗させる（不完全な状態で稼働しない）。終了フックの例外は `logger.exception` で記録し、残りの終了フックの実行を続ける

## Requirements Traceability

| Requirement | Summary | Components | Interfaces | Flows |
|-------------|---------|------------|------------|-------|
| 1.1, 1.2 | 地図クリック・ドラッグで位置入力 | SpotMapScript, SpotForm 画面 | `initSpotFormMap` | — |
| 1.3 | 保存して一覧表示 | SpotsRouter, SpotService | `POST /spots`, `create_spot` | 登録・編集 |
| 1.4 | 種別3択 | SpotType, SpotForm 画面 | `SpotType.label_ja` | — |
| 1.5 | 比較対象フラグ初期値 | SpotInput, SpotForm 画面 | `SpotInput.is_comparison_target=True` | — |
| 1.6, 1.7 | メモ・観測地点コード保存 | SpotInput, SpotService | `create_spot` | 登録・編集 |
| 1.8 | 保存失敗時のメッセージ | SpotsRouter, Logging | `POST /spots` 500、`logger.exception` | 登録・編集 |
| 2.1〜2.8, 2.10 | 入力検証 | SpotInput, GeoConstants, SpotService | `parse_spot_form`, `JAPAN_LAT_RANGE` 等, `DuplicateSpotNameError` | 登録・編集 |
| 2.9 | エラー時に入力保持 | SpotsRouter, SpotForm 画面, SpotMapScript | 422 再描画 | 登録・編集 |
| 3.1, 3.2 | 方位の定義と説明 | SpotInput, SpotForm 画面 | `sea_bearing_deg` | — |
| 3.3〜3.5 | 方位矢印・地図で方位指定 | SpotMapScript | `computeBearingDeg`, `drawBearingArrow` | — |
| 4.1, 4.4 | 一覧表示・空状態 | SpotsRouter, SpotList 画面 | `GET /spots`, `list_spots` | — |
| 4.2, 4.3 | 地図マーカー表示 | SpotMapScript, SpotList 画面 | `initSpotListMap` | — |
| 4.5 | フラグ切り替え（部分更新） | SpotsRouter, SpotService | `POST /spots/{id}/comparison-target`, `set_comparison_target` | — |
| 4.6 | 共有された最新内容 | Database, SpotService | `list_spots`（毎回 DB から読む） | — |
| 5.1〜5.5 | 編集 | SpotsRouter, SpotService, SpotInput | `GET /spots/{id}/edit`, `POST /spots/{id}`, `update_spot` | 登録・編集 |
| 6.1〜6.4 | 削除 | SpotsRouter, SpotService, SpotList 画面 | `DELETE /spots/{id}`, `delete_spot` | — |
| 7.1〜7.7 | 他機能への提供 | SpotService, SpotModels | `list_spots`, `list_comparison_targets`, `get_spot`, `SpotDTO`, `SpotType` | — |
| 8.1, 8.2, 8.10 | 共通レイアウト・出典 | LayoutRegistry, Templating, BaseLayout | `LayoutContext`, `REQUIRED_ATTRIBUTIONS`, `base.html` | — |
| 8.3, 8.4 | 地図上の帰属・タイル利用 | SpotMapScript | `createBaseMap` | — |
| 8.5, 8.6 | 保存領域の初期化・永続 | Database, AppFactory | `init_db` | 起動 |
| 8.7, 8.9 | トップ・404 | AppFactory, BaseLayout | `GET /` → `/spots`、404 ハンドラ | — |
| 8.8 | 認証なし | AppFactory | 認証ミドルウェアを持たない | — |
| 8.10 | 後続機能の画面にも共通レイアウト・共通基盤 | FeatureRegistry, Templating, AppFactory, Logging, GeoConstants, TimeUtils | `FeatureModule`（起動・終了フック）, `base.html` の継承, `configure_logging`, `app.core.geo`, `now_jst` | 起動 |

## Components and Interfaces

| Component | Domain/Layer | Intent | Req Coverage | Key Dependencies | Contracts |
|-----------|--------------|--------|--------------|------------------|-----------|
| Settings | core / config | 環境変数からの設定（接頭辞規約） | 8.5, 8.10 | pydantic-settings (P0) | State |
| Logging | core / config | `app.*` ロガーの設定 | 1.8, 8.10 | logging (P2) | Service |
| TimeUtils | core / util | Asia/Tokyo aware な現在時刻（唯一の時計） | 8.6, 8.10 | zoneinfo (P2) | Service |
| GeoConstants | core / util | 日本周辺の座標範囲と潮位観測地点コード形式 | 2.4, 2.10, 8.10 | — | State |
| Database | core / data | Base、TZDateTime、エンジン、セッション、init_db | 4.6, 8.5, 8.6 | SQLAlchemy (P0) | Service, State |
| LayoutRegistry | core / ui | ナビ項目と出典の定義・マージ | 8.1, 8.2, 8.10 | — | State |
| FeatureRegistry | core / app | 機能モジュール登録の型 | 8.10 | FastAPI (P0) | Service |
| Templating | core / ui | 複数ディレクトリの Jinja2 環境 | 8.1, 8.10 | Jinja2 (P0) | Service |
| AppFactory | core / app | アプリ生成、ロギング設定、lifespan（起動・終了フック）、404、`/` | 8.5〜8.10 | Database, FeatureRegistry, Logging (P0) | Service, API |
| BaseLayout | core / templates | 共通ヘッダー・フッター・404 画面 | 8.1, 8.2, 8.9 | LayoutRegistry (P0) | — |
| SpotModels | spots / public | `SpotType`、`SpotDTO` | 1.4, 7.1, 7.5, 7.7 | Pydantic (P0) | State |
| SpotRecord | spots / data | `spots` テーブル | 1.3, 2.2, 8.6 | Database (P0) | State |
| SpotInput | spots / validation | フォーム入力の検証・正規化 | 1.5〜1.7, 2.1〜2.8, 2.10, 3.1 | Pydantic (P0) | Service |
| SpotService | spots / service | CRUD と公開読み取り | 1.3, 2.2, 4.1, 4.5, 4.6, 5.2〜5.5, 6.2, 6.4, 7.1〜7.7 | SpotRecord, Database (P0) | Service |
| SpotsRouter | spots / http | 画面と htmx エンドポイント | 1.3, 1.8, 2.9, 4.1, 4.4, 4.5, 5.1〜5.4, 6.1〜6.4 | SpotService, SpotInput, Templating (P0) | API |
| SpotsFeature | spots / app | spots の `FeatureModule` | 8.10 | FeatureRegistry (P0) | State |
| SpotMapScript | spots / browser | 地図での位置・方位入力と一覧マーカー | 1.1, 1.2, 2.9, 3.3〜3.5, 4.2, 4.3, 8.3, 8.4 | Leaflet (P0), OSM タイル (P0) | — |
| SpotList / SpotForm 画面 | spots / templates | 一覧・フォームのテンプレート | 1.4, 3.2, 4.1, 4.4, 5.1, 6.1 | BaseLayout (P0) | — |

### core

#### Database

| Field | Detail |
|-------|--------|
| Intent | 全機能共通の SQLAlchemy 基盤（Base、型、エンジン、セッション、初期化） |
| Requirements | 4.6, 8.5, 8.6 |

**Responsibilities & Constraints**
- 共通 `Base(DeclarativeBase)` を1つだけ提供する。全機能の ORM クラスはこれを継承し、テーブルは `Base.metadata` に集約される
- SQLite の接続時に `PRAGMA foreign_keys=ON` を設定する。`check_same_thread=False`
- `init_db` は SQLite ファイルの親ディレクトリを作成し、`Base.metadata.create_all` を実行する（冪等。既存テーブル・データは変更しない）
- `TZDateTime`: 保存時に aware datetime を UTC に変換して naive で格納、読込時に UTC として解釈し Asia/Tokyo aware に変換して返す。naive datetime の保存は `ValueError`

**Dependencies**
- Inbound: AppFactory — 起動時初期化 (P0)、SpotRecord / 将来の conditions ORM — Base 継承 (P0)、SpotsRouter / 他機能ルーター — `get_session` (P0)
- External: SQLAlchemy 2.x (P0)

**Contracts**: Service [x] / State [x]

##### Service Interface
```python
class Base(DeclarativeBase): ...

class TZDateTime(TypeDecorator[datetime]):
    impl = DateTime
    cache_ok = True

def build_engine(settings: Settings) -> Engine: ...
def build_session_factory(engine: Engine) -> sessionmaker[Session]: ...
def init_db(engine: Engine) -> None: ...
def get_session(request: Request) -> Iterator[Session]:
    """FastAPI 依存関数。request.app.state.session_factory からリクエスト単位の Session を生成し、終了時に close。"""
@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """リクエスト外（起動フック等）用。正常終了で commit、例外で rollback、最後に close。"""
```
- Preconditions: `init_db` 呼び出し時点で、対象機能の ORM モジュールが import 済みであること（`FeatureModule` を定義する `feature.py` が保証する）
- Postconditions: `init_db` 後、`Base.metadata` の全テーブルが存在する
- Invariants: エンジン・セッションファクトリはアプリごとに1つ（`app.state.engine`、`app.state.session_factory`）。モジュールグローバルにしないことで、テストごとに別 DB を使える
- テスト: 全機能のテストは `build_engine` を `tmp_path` 配下の一時ファイル SQLite で使う。インメモリ SQLite（`sqlite://`）はスレッド間で共有されず、TestClient のワーカースレッドから別 DB に見えるため使わない

#### LayoutRegistry

| Field | Detail |
|-------|--------|
| Intent | 共通レイアウトに描画するナビ項目と出典を保持・マージする |
| Requirements | 8.1, 8.2, 8.10 |

**Contracts**: State [x]

##### State Management
```python
@dataclass(frozen=True)
class NavItem:
    label: str          # 例: "釣り場"
    href: str           # 例: "/spots"
    order: int = 100    # 昇順に表示

@dataclass(frozen=True)
class AttributionEntry:
    key: str            # 重複排除キー: "osm" | "open_meteo" | "jma" | 機能が追加するキー
    text: str           # 表示文言
    url: str | None     # リンク先（なければ None）
    license_note: str | None  # 例: "CC BY 4.0"

REQUIRED_ATTRIBUTIONS: tuple[AttributionEntry, ...]   # 表示順 osm → open_meteo → jma（各要素の key）
# osm:        "© OpenStreetMap contributors", https://www.openstreetmap.org/copyright
# open_meteo: "Weather data by Open-Meteo.com", https://open-meteo.com/, "CC BY 4.0"
# jma:        "出典：気象庁ホームページ（潮位表）を加工して作成", https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php, "政府標準利用規約 2.0"

@dataclass(frozen=True)
class LayoutContext:
    app_name: str
    nav_items: tuple[NavItem, ...]
    attributions: tuple[AttributionEntry, ...]

def build_layout_context(app_name: str, nav_items: Iterable[NavItem],
                         extra_attributions: Iterable[AttributionEntry]) -> LayoutContext: ...
```
- `REQUIRED_ATTRIBUTIONS` は出典の文言・URL・ライセンス表記の唯一の正本。`key` はアンダースコア区切り（`osm` / `open_meteo` / `jma`）で固定する。marine-conditions は自分の Attribution 定数（取得結果に付ける出典）を、`REQUIRED_ATTRIBUTIONS` から `key == "open_meteo"` / `key == "jma"` の要素を選んで組み立て、文言を重複定義しない（conditions → core の import は許可。core は機能を import しない）
- `build_layout_context` は `REQUIRED_ATTRIBUTIONS` を先頭に置き、`extra_attributions` のうち `key` が既出のものは無視する（必須文言を機能側で上書きできない）。ナビ項目は `order`、`label` の順で並べる
- 生成した `LayoutContext` は `app.state.layout` に保持し、`base.html` が `request.app.state.layout` から描画する

#### FeatureRegistry

| Field | Detail |
|-------|--------|
| Intent | 機能パッケージをアプリへ組み込むための登録データ型（後続機能の拡張点） |
| Requirements | 8.10 |

**Contracts**: Service [x]

##### Service Interface
```python
StartupHook = Callable[[FastAPI], Awaitable[None] | None]
# 引数は app。セッションファクトリは app.state.session_factory から得る（session_scope と併用）
ShutdownHook = Callable[[FastAPI], Awaitable[None] | None]
# 引数は app。HTTP クライアントのクローズなど後始末に使う

@dataclass(frozen=True)
class StaticMount:
    url_path: str      # 例: "/static/spots"
    directory: Path
    name: str          # 例: "spots-static"（url_for 用）

@dataclass(frozen=True)
class FeatureModule:
    name: str                                         # 例: "spots", "conditions"
    routers: tuple[APIRouter, ...] = ()
    static_mounts: tuple[StaticMount, ...] = ()
    nav_items: tuple[NavItem, ...] = ()
    attributions: tuple[AttributionEntry, ...] = ()
    startup_hooks: tuple[StartupHook, ...] = ()       # init_db の後、機能順・登録順で実行
    shutdown_hooks: tuple[ShutdownHook, ...] = ()     # lifespan 終了時、機能の逆順で実行
```
- フックの実行規則（lifespan、`app/core/app_factory.py`）:
  - 起動: `init_db` の後、`features` の並び順に各機能の `startup_hooks` を順に呼ぶ。戻り値が awaitable なら await する。例外は起動失敗として送出する。その際、既に起動フックが完了した機能の `shutdown_hooks` を逆順に実行してから例外を再送出する（例: conditions の HTTP クライアントを閉じる）
  - 終了: `features` の逆順に各機能の `shutdown_hooks` を順に呼ぶ（awaitable なら await）。例外は `logger.exception` で記録し、残りの終了フックの実行を続ける
- 後続機能の組み込み手順（全機能向けの契約）:
  1. `app/<feature>/orm.py` で `app.core.db.Base` を継承してテーブルを定義する（日時列は `TZDateTime`、現在時刻は `app.core.time.now_jst()`）
  2. `app/<feature>/feature.py` で自機能の `orm` モジュールを import し、`<NAME>_FEATURE = FeatureModule(...)` を定義する（例: `CONDITIONS_FEATURE`、`COMPARISON_FEATURE`。観測地点マスタの初期投入などは `startup_hooks`、HTTP クライアントのクローズなどは `shutdown_hooks` に置く）
  3. `app/main.py` の変更は「`feature.py` からの import 1行」と「`DEFAULT_FEATURES` への append 1要素」だけ
  4. 出典の3件はコアが常に表示する。追加の出典が必要なときだけ `attributions` に別の `key` で渡す
  5. 画面は `app/<feature>/templates/<feature>/...` に置き、`base.html` を継承する
  6. 機能固有の設定は環境変数接頭辞 `LETSFISHING_<FEATURE>_` を使う（Settings 参照）
- `DEFAULT_FEATURES` の意図した順序は `spots` → `conditions` → `comparison`（依存される側が先に起動し、後に終了する）。本 spec の時点では `SPOTS_FEATURE` のみ
- `name` の重複はアプリ生成時に `ValueError`

#### Templating

| Field | Detail |
|-------|--------|
| Intent | 全機能で共有する `Jinja2Templates` インスタンス |
| Requirements | 8.1, 8.10 |

- `app/core/templates` と、`app/*/templates`（存在するもの）を探索ディレクトリにした単一の `templates: Jinja2Templates` を提供する。機能テンプレートは `<feature>/...` の名前空間に置く規約とし、名前衝突を防ぐ
- Jinja のグローバルに `SpotType` などの機能固有値は登録しない（各ルーターがコンテキストで渡す）

#### AppFactory

| Field | Detail |
|-------|--------|
| Intent | 設定と機能モジュールからアプリを組み立てる |
| Requirements | 8.5, 8.6, 8.7, 8.8, 8.9 |

**Contracts**: Service [x] / API [x]

##### Service Interface
```python
def create_app(settings: Settings | None = None,
               features: Sequence[FeatureModule] = ()) -> FastAPI: ...
```
- 処理: `configure_logging()` → エンジン・セッションファクトリを `app.state` に格納 → `LayoutContext` を構築 → `/static/core` と各機能の静的ディレクトリをマウント → 各機能のルーターを登録 → lifespan 開始時に `init_db` と各 `startup_hooks`（機能順）を実行、終了時に各 `shutdown_hooks`（機能の逆順）を実行（規則は FeatureRegistry 参照）
- 認証・セッションのミドルウェアは追加しない（8.8）

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | / | — | 307 → `/spots` | — |
| （任意） | 未定義パス | — | 404 `errors/not_found.html`（共通レイアウト、トップへのリンク） | — |

- 404 ハンドラは `StarletteHTTPException` の 404 を受け、`Accept` に `text/html` を含む場合は HTML、そうでなければ JSON `{"detail": ...}` を返す

#### Settings / Logging / TimeUtils / GeoConstants（summary）
- `Settings`: `app_name: str = "LetsFishing"`、`database_url: str = "sqlite:///./data/letsfishing.db"`、環境変数接頭辞 `LETSFISHING_`
- 環境変数接頭辞の規約: core は `LETSFISHING_`、各機能は自分の設定クラス（pydantic-settings）で `LETSFISHING_<FEATURE>_` を使う（例: `LETSFISHING_CONDITIONS_*`、`LETSFISHING_COMPARISON_CONFIG_PATH`）。core の `Settings` に機能固有の項目を追加しない
- `logging_config.py`: `configure_logging() -> None`。`app` ロガー（`app.*` の親）を INFO レベルで stderr のハンドラに出力する。冪等（複数回の `create_app` でハンドラを重複追加しない）。`create_app` の先頭で呼ぶ。各モジュールは `logging.getLogger(__name__)` を使い、独自にハンドラを設定しない。アクセスログは uvicorn に任せる
- `time.py`: `JST = ZoneInfo("Asia/Tokyo")`、`now_jst() -> datetime`（aware）、`ensure_aware(dt) -> datetime`（naive は `ValueError`）。`now_jst()` は全機能が使う唯一の時計（テストではこれをモンキーパッチして時刻を固定する）。`datetime.now()` を機能コードで直接呼ばない
- `geo.py`（本 spec が所有し、全機能が共有する）:
  ```python
  JAPAN_LAT_RANGE: tuple[float, float] = (20.0, 46.0)    # 緯度（度）、両端を含む
  JAPAN_LON_RANGE: tuple[float, float] = (122.0, 154.0)  # 経度（度）、両端を含む
  TIDE_STATION_CODE_PATTERN: str = r"^[A-Z0-9]{2}$"      # 気象庁潮位表の地点記号の形式
  ```
  spots の入力検証と `spots` テーブルの CHECK 制約はこれらを参照する。marine-conditions も同じ定数を import して使う

#### BaseLayout（summary）
- `base.html`: `{% block title %}`、`{% block head_extra %}`（Leaflet などを機能側で追加）、ヘッダー（アプリ名、`layout.nav_items`）、`{% block content %}`、`partials/footer.html`。htmx 2.0.4 を全ページで読み込む
- `footer.html`: `layout.attributions` を順に表示。`url` があればリンク、`license_note` があれば併記
- `errors/not_found.html`: 「ページが見つかりません」とトップへのリンク。`message` を受け取れば差し替え（spots の「釣り場が見つかりません」に再利用）

### spots

#### SpotModels（公開 DTO）

| Field | Detail |
|-------|--------|
| Intent | 他機能へ渡す釣り場の型 |
| Requirements | 1.4, 7.1, 7.5, 7.7 |

**Contracts**: State [x]

```python
class SpotType(StrEnum):
    BREAKWATER = "breakwater"   # 堤防
    ROCKY = "rocky"             # 磯
    SURF = "surf"               # サーフ

    @property
    def label_ja(self) -> str: ...   # "堤防" | "磯" | "サーフ"

class SpotDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    name: str
    lat: float                  # 緯度（度、WGS84）
    lon: float                  # 経度（度、WGS84）
    spot_type: SpotType
    sea_bearing_deg: int        # 0〜359。岸から海へ向かう方向。北=0、時計回り
    memo: str | None            # 空のメモは None
    is_comparison_target: bool
    tide_station_override: str | None  # 英大文字・英数字2文字（気象庁潮位表の地点記号）。存在確認はしていない
```
- `frozen=True` により、他機能が DTO を書き換えようとすると `ValidationError`。DTO は ORM と切り離された値なので保存内容に影響しない（7.7）
- 緯度経度は全プロジェクトで度を前提とし、`lat` / `lon` を単位なしの名前で使う（単位命名規約の例外として明記）

#### SpotRecord（ORM、非公開）

| Field | Detail |
|-------|--------|
| Intent | `spots` テーブルのマッピング |
| Requirements | 1.3, 2.2, 8.6 |

- 定義は「Data Models / Physical Data Model」を参照。`app.spots` の外から import しない

#### SpotInput（入力検証、非公開）

| Field | Detail |
|-------|--------|
| Intent | フォーム値の検証・正規化と、日本語のフィールド別エラーへの変換 |
| Requirements | 1.5, 1.6, 1.7, 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.10, 3.1, 5.3 |

**Contracts**: Service [x]

```python
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE, TIDE_STATION_CODE_PATTERN

NAME_MAX_LEN = 50
MEMO_MAX_LEN = 1000
# 座標範囲・観測地点コード形式は app.core.geo の定数を参照し、ここでは再定義しない

class SpotInput(BaseModel):
    name: str                         # strip 後 1〜50 文字
    lat: float                        # JAPAN_LAT_RANGE（20.0〜46.0）
    lon: float                        # JAPAN_LON_RANGE（122.0〜154.0）
    spot_type: SpotType
    sea_bearing_deg: int              # 0〜359（小数文字列は不可）
    memo: str | None = None           # strip 後空なら None、1000 文字以下
    is_comparison_target: bool = True
    tide_station_override: str | None = None  # strip・upper 後、空なら None、TIDE_STATION_CODE_PATTERN に一致

FormErrors = dict[str, str]          # フィールド名 → 日本語メッセージ。位置欄は "location" キー

def parse_spot_form(form: Mapping[str, str]) -> SpotInput | FormErrors: ...
```
- `lat` / `lon` のどちらかが空なら `location` に「地図をクリックして位置を指定してください」（2.3）。範囲外なら `location` に「日本周辺（緯度20〜46度、経度122〜154度）の範囲外です」（2.4。数値は `JAPAN_LAT_RANGE` / `JAPAN_LON_RANGE` から組み立てる）
- チェックボックス `is_comparison_target` は値の有無で真偽を決める（フォーム未送信時の既定値は新規画面のチェック状態で 1.5 を満たす）
- 一つの呼び出しで全フィールドのエラーを集めて返す（2.9）
- 観測地点コードは形式のみ。存在確認はしない（2.10）

#### SpotService

| Field | Detail |
|-------|--------|
| Intent | 釣り場の唯一の書き込み経路と、他機能向けの読み取り口 |
| Requirements | 1.3, 1.6, 1.7, 2.2, 4.1, 4.5, 4.6, 5.2, 5.3, 5.4, 5.5, 6.2, 6.4, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7 |

**Responsibilities & Constraints**
- 書き込み関数は1呼び出し＝1トランザクションで、成功時に commit、例外時に rollback する
- 返り値は常に `SpotDTO`。`SpotRecord` を外へ返さない
- 一覧の並び順は `name` の昇順（SQLite の既定照合順）、同名はありえないので安定
- 名前の重複確認は「strip 後の名前が一致し、id が自分以外」（5.5）。DB の UNIQUE 制約違反（`IntegrityError`）も `DuplicateSpotNameError` に変換する（同時登録の競合対策）

**Dependencies**
- Inbound: SpotsRouter — UI 操作 (P0)、spot-comparison — 読み取り (P0)、marine-conditions は直接依存しない（座標とコードは comparison 経由で引数として渡る）
- Outbound: SpotRecord、Database (P0)

**Contracts**: Service [x]

##### Service Interface
```python
class SpotRegistryError(Exception): ...
class SpotNotFoundError(SpotRegistryError):
    spot_id: int
class DuplicateSpotNameError(SpotRegistryError):
    name: str

# --- 公開（他機能が使ってよい読み取り関数） ---
def list_spots(session: Session) -> list[SpotDTO]: ...
def list_comparison_targets(session: Session) -> list[SpotDTO]: ...
def get_spot(session: Session, spot_id: int) -> SpotDTO | None: ...

# --- spots 内部（SpotsRouter 専用の書き込み関数） ---
def create_spot(session: Session, data: SpotInput) -> SpotDTO: ...                  # raises DuplicateSpotNameError
def update_spot(session: Session, spot_id: int, data: SpotInput) -> SpotDTO: ...    # raises SpotNotFoundError, DuplicateSpotNameError
def set_comparison_target(session: Session, spot_id: int, value: bool) -> SpotDTO: ...  # raises SpotNotFoundError
def delete_spot(session: Session, spot_id: int) -> None: ...                        # raises SpotNotFoundError
```
- Preconditions: `session` は `get_session`（リクエスト内）または `session_scope`（リクエスト外）で得たもの
- Postconditions: `get_spot` は存在しなければ `None`（7.4、例外にしない）。`list_comparison_targets` は `is_comparison_target=True` のみを `list_spots` と同じ順序で返す（7.2）。書き込み関数は `updated_at` を `now_jst()` に更新する
- `SQLAlchemyError`（障害）はそのまま送出し、SpotsRouter が 1.8 のメッセージに変換する

#### SpotsRouter

| Field | Detail |
|-------|--------|
| Intent | 釣り場の画面と htmx 部分更新 |
| Requirements | 1.3, 1.8, 2.9, 4.1, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4 |

**Contracts**: API [x]

##### API Contract
| Method | Endpoint | Request | Response | Errors |
|--------|----------|---------|----------|--------|
| GET | /spots | query `notice`（`created`/`updated`/`deleted`/`not_found`、任意） | 200 `spots/list.html` | — |
| GET | /spots/new | — | 200 `spots/form.html`（`is_comparison_target` チェック済み） | — |
| POST | /spots | form: name, lat, lon, spot_type, sea_bearing_deg, memo, is_comparison_target, tide_station_override | 303 → `/spots?notice=created` | 422 フォーム再表示（入力保持＋エラー）、500 フォーム再表示（保存失敗メッセージ） |
| GET | /spots/{spot_id}/edit | — | 200 `spots/form.html`（現在値） | 404 `errors/not_found.html`（釣り場が見つかりません） |
| POST | /spots/{spot_id} | 同上 form | 303 → `/spots?notice=updated` | 404、422、500 |
| POST | /spots/{spot_id}/comparison-target | form: `value`（`true`/`false`） | 200 `spots/partials/spot_row.html` | 404 → レスポンスヘッダー `HX-Redirect: /spots?notice=not_found` |
| DELETE | /spots/{spot_id} | htmx（`hx-confirm` で事前確認） | 200 + `HX-Redirect: /spots?notice=deleted` | 404 相当: 200 + `HX-Redirect: /spots?notice=not_found` |

- 一覧の地図用データは `list.html` に `tojson` で埋め込む（id, name, lat, lon, spot_type ラベル, sea_bearing_deg, 編集 URL）。別 API は設けない
- 削除の確認取消（6.3）は `hx-confirm` によりリクエスト自体が送られないことで満たす
- `notice` は固定キーのみ解釈し、それ以外は無視する（任意文字列をそのまま表示しない）
- 比較対象フラグは「切り替え」ではなく目標値 `value` を送る（二重送信でも結果が同じ）

#### SpotsFeature（summary）
- `SPOTS_FEATURE = FeatureModule(name="spots", routers=(router,), static_mounts=(StaticMount("/static/spots", <spots/static>, "spots-static"),), nav_items=(NavItem("釣り場", "/spots", 10),))`
- モジュール先頭で `app.spots.orm` を import し、`spots` テーブルを `Base.metadata` に登録する

#### SpotMapScript（summary）

| Field | Detail |
|-------|--------|
| Intent | Leaflet による地図表示、位置・方位の入力補助、一覧マーカー |
| Requirements | 1.1, 1.2, 2.9, 3.3, 3.4, 3.5, 4.2, 4.3, 8.3, 8.4 |

- 公開関数（グローバル `SpotMap` 名前空間）:
  - `createBaseMap(elementId)`: OSM 標準タイル（`maxZoom: 19`、attribution「© OpenStreetMap contributors」＋ copyright へのリンク）。初期表示は日本全体（中心 36.5, 137.0、ズーム 5）
  - `initSpotFormMap(config)`: フォームの lat/lon/方位入力欄と連動。クリックでマーカー設置（1.1）、ドラッグで更新（1.2）、方位入力の `input` イベントで矢印再描画（3.3）、「地図で方位を指定」ボタン後の次のクリックで `computeBearingDeg` を方位欄へ反映（3.4）、位置未指定時は案内表示のみ（3.5）。初期値（編集時や 422 再表示時）があればマーカーと矢印を復元（2.9、5.1）
  - `initSpotListMap(elementId, spots)`: 全マーカー表示、`fitBounds`（4.2）。0件なら日本全体。ポップアップに名前・種別・方位・編集リンク（4.3）
  - `computeBearingDeg(lat1, lon1, lat2, lon2) -> int`: 大圏初期方位を 0〜359 の整数（四捨五入、360 は 0）で返す純粋関数
- 矢印は釣り場から方位方向へ約 500 m の折れ線（`L.polyline`）で描く
- タイルの先読み・オフライン保存プラグインは使わない。`L.tileLayer` の既定動作（表示範囲＋既定バッファ）のみ（8.4）

#### SpotList / SpotForm 画面（summary）
- `list.html`: `base.html` 継承、`head_extra` で Leaflet CSS/JS と `spot_map.js`。新規登録ボタン、`notice` メッセージ、地図、表（名前、種別ラベル、方位「180°」、比較対象チェックボックス（`hx-post` で `spot_row.html` 差し替え）、観測地点コード、編集リンク、削除ボタン（`hx-delete` + `hx-confirm="「{name}」を削除しますか？"`））。0件なら空状態メッセージと新規登録リンク（4.4）
- `form.html`: 新規・編集共通。地図、lat/lon（読み取り専用表示＋hidden ではなく readonly の入力欄で送信）、名前、種別ラジオ（3択、1.4）、方位の数値入力（0〜359、ヘルプ「岸から海を向いた方角。北=0°、東=90°、南=180°、西=270°。例: 南に開けた海岸は180°」3.2）、「地図で方位を指定」ボタン、メモ、比較対象チェックボックス、観測地点コード（ヘルプ「通常は空欄。空欄なら最寄りの観測地点が自動で使われます」）。フィールド別エラーと全体エラーの表示領域

## Data Models

### Domain Model
- 集約: 釣り場（Spot）1つ。他エンティティとの関連は持たない
- 値オブジェクト: 種別（SpotType）、海側の方位（0〜359 の整数度）、位置（緯度・経度）
- 不変条件: 名前は strip 後に一意で 1〜50 文字。位置は日本周辺の範囲内。方位は 0〜359。観測地点コードは None か英大文字英数字2文字。メモは None か 1〜1000 文字

### Physical Data Model（SQLite）

**テーブル `spots`**
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | INTEGER | PK, autoincrement | |
| name | VARCHAR(50) | NOT NULL, UNIQUE | strip 済み |
| lat | FLOAT | NOT NULL, CHECK 20 ≤ lat ≤ 46 | 度 |
| lon | FLOAT | NOT NULL, CHECK 122 ≤ lon ≤ 154 | 度 |
| spot_type | VARCHAR(16) | NOT NULL, CHECK IN ('breakwater','rocky','surf') | SQLAlchemy `Enum(SpotType, native_enum=False, values_callable=...)` で値を保存 |
| sea_bearing_deg | INTEGER | NOT NULL, CHECK 0 ≤ x ≤ 359 | |
| memo | TEXT | NULL | |
| is_comparison_target | BOOLEAN | NOT NULL, DEFAULT 1 | |
| tide_station_override | VARCHAR(2) | NULL | 形式のみ検証 |
| created_at | TZDateTime | NOT NULL | UTC で保存、Asia/Tokyo で読み出し |
| updated_at | TZDateTime | NOT NULL | 同上 |

- インデックス: `name` の UNIQUE インデックスのみ（件数は数十件規模）
- CHECK 制約は SpotInput の検証と同じ `app.core.geo` の定数（`JAPAN_LAT_RANGE` / `JAPAN_LON_RANGE`）から生成する二重の防御。CHECK 違反は通常経路では起こらない。`tide_station_override` の形式は SQLite の CHECK では正規表現を使えないため SpotInput のみで検証する

### Data Contracts & Integration
- 他機能への受け渡しは Python 呼び出しで `SpotDTO` を返す（シリアライズ不要）。JSON が必要な場合は `SpotDTO.model_dump(mode="json")`（`spot_type` は値文字列）
- marine-conditions への受け渡しは spot-comparison が `SpotDTO.lat` / `lon` / `tide_station_override` を引数として渡す想定。spots と conditions は互いに import しない

## Error Handling

### Error Strategy
- 入力エラーはフィールド単位で集約し、422 でフォームを再表示（入力値・マーカー・矢印を保持）
- 対象なしは編集画面では 404 画面、htmx 操作では `HX-Redirect` で一覧へ戻し「釣り場が見つかりませんでした（他の利用者が削除した可能性があります）」を表示
- DB 障害（`SQLAlchemyError`）はロールバックし、フォーム操作では 500 でフォーム再表示＋「保存できませんでした。時間をおいて再度お試しください」、それ以外は共通の 500 応答

### Error Categories and Responses
| Category | Trigger | Response | Requirement |
|----------|---------|----------|-------------|
| 入力エラー | `parse_spot_form` が `FormErrors` | 422 + フィールド別メッセージ | 2.1〜2.9 |
| 名前重複 | `DuplicateSpotNameError` | 422 + 名前欄メッセージ | 2.2, 5.5 |
| 対象なし | `SpotNotFoundError` / `get_spot` が None | 404 画面 / `HX-Redirect ...not_found` | 5.4, 6.4 |
| 保存失敗 | `SQLAlchemyError` | 500 + フォーム再表示 | 1.8 |
| 未定義パス | Starlette 404 | 共通レイアウトの 404 画面 | 8.9 |

### Monitoring
- 標準 `logging`。`create_app` が `configure_logging()` で `app.*` ロガーを INFO で stderr に出す。DB 障害は `logger.exception` で記録。終了フックの失敗も同様に記録する。アクセスログは uvicorn に任せる

## Testing Strategy

### Unit Tests
- `parse_spot_form`: 名前の空・51文字・前後空白、緯度経度の欠落と範囲外（境界 20/46/122/154 を含む）、種別外の値、方位 -1/360/"12.5"、メモ 1001 文字、観測地点コード「tk」→「TK」、「TOK」「T!」はエラー、空→None、複数エラーの同時返却（1.5〜1.7、2.1〜2.8、2.10）
- `TZDateTime`: aware 値の往復で Asia/Tokyo aware が返る、naive は ValueError
- `build_layout_context`: 必須3出典が常に先頭（key が `osm` / `open_meteo` / `jma` の順）、同 key の追加は無視、別 key は追加（8.2、8.10）
- 設定・時刻・地理定数: `LETSFISHING_DATABASE_URL` で保存先が変わる、`now_jst()` が Asia/Tokyo aware、`app.core.geo` の定数値（8.5、8.10）
- `SpotType.label_ja` と `SpotDTO` の frozen（変更で ValidationError）（1.4、7.5、7.7）

### Integration Tests（tmp_path の一時ファイル SQLite。インメモリ DB は使わない）
- `create_spot` → `list_spots` が名前順で返る、`list_comparison_targets` がフラグ有効のみを同順で返す、`get_spot` 不在で None（7.1〜7.4）
- 重複名の作成・更新で `DuplicateSpotNameError`、自分自身の名前での更新は成功（2.2、5.5）
- `update_spot` で観測地点コードを空にすると None になる（5.3）、`delete_spot` / `update_spot` / `set_comparison_target` の不在 id で `SpotNotFoundError`（5.4、6.4）
- `create_app` → 登録 → アプリを作り直し（同じ DB ファイル）→ 釣り場が残っている。DB ファイルがない状態での起動で自動作成（8.5、8.6）
- テスト用 `FeatureModule`（ダミールーター＋`base.html` 継承テンプレート＋追加出典＋起動・終了フック）を渡すと、ナビ・フッター・起動フック実行が反映される（8.10）
- フック: 同期・非同期の起動フックがともに `app` を受け取り機能順に実行される（`app.state.session_factory` が使える）、終了フックが機能の逆順に実行される、失敗する終了フックがあっても残りが実行されログに記録される、`configure_logging` を複数回呼んでもハンドラが重複しない（8.10）

### HTTP Tests（TestClient）
- `GET /` が `/spots` へリダイレクト、未定義パスで共通レイアウトの 404（8.7、8.9）
- 全画面のフッターに3出典の文言と Open-Meteo リンク・CC BY 4.0 が含まれる、認証なしで全画面が 200（8.1、8.2、8.8）
- `POST /spots` 正常系で 303 と一覧に表示、検証エラーで 422 と入力値保持、DB 障害（service をモンキーパッチで `OperationalError`）で 500 と保存失敗メッセージ（1.3、1.8、2.9）
- 一覧の空状態メッセージ、一覧の列内容（種別ラベル、方位、観測地点コード）、地図データの埋め込み（4.1、4.4）
- `POST /spots/{id}/comparison-target` で行パーシャルが返り値が保存される、`DELETE /spots/{id}` で `HX-Redirect`、不在 id での各操作（4.5、5.4、6.2、6.4）
- 編集画面に現在値が入っている（5.1）、新規画面の比較対象チェック済み（1.5）、方位ヘルプ文言（3.2）、`hx-confirm` 属性の存在（6.1）

### E2E Tests（任意、pytest-playwright。OSM タイル要求はルートでブロックしてネットワークに出ない）
- 新規画面で地図クリック → lat/lon 反映、マーカードラッグ → 更新（1.1、1.2）
- 方位入力で矢印が描画、方位指定モードで真東クリック → 90 付近、位置未指定時は案内表示（3.3〜3.5）
- 一覧でマーカーのポップアップに名前と編集リンク（4.2、4.3）、地図の帰属表示（8.3）

## Security Considerations
- 認証なし（信頼できる少人数前提、8.8）。インターネットに公開する場合の保護は運用側（リバースプロキシ等）の責任とし、本 spec の対象外
- Jinja2 の自動エスケープを有効のまま使う（名前・メモは利用者入力）。地図データは `tojson` で埋め込む
- `notice` パラメータは固定キーのみ解釈
- CDN スクリプトは版固定＋SRI

## Performance & Scalability
- 想定規模: 釣り場数十件、同時利用者数人。一覧は全件取得で十分（ページングなし）
- SQLite への書き込みは低頻度。同期セッションで問題ない
