# Research & Design Decisions: spot-comparison

## Summary
- **Feature**: `spot-comparison`
- **Discovery Scope**: Extension（spot-registry が用意する共通基盤と、spot-registry / marine-conditions の公開インターフェースへの統合。外部 API には直接アクセスしない）
- **Key Findings**:
  - 上流の公開インターフェースだけで要件をすべて満たせる。`list_comparison_targets(session)` が名前順の比較対象を `SpotDTO` で返し、`ConditionsService.get_conditions(...)` が `MarineConditions`（時間別・日別・格子点・潮位ソース・取得状態・出典）を返す
  - spots の読み取りは同期 `Session`、conditions は `async`。比較画面のエンドポイントは `async` にし、spots の読み取りだけをスレッドに逃がす
  - marine-conditions のキャッシュは「丸め座標 × 取得窓（今日〜3 日後）」単位。比較側が常に同じ窓（今日〜3 日後）を要求すれば、日付の切り替えや詳細表示は外部呼び出しを生まない

## Research Log

### 上流 spot-registry の公開契約
- **Context**: 比較対象の一覧、種別、海側の方位、共通基盤の拡張点を確認する
- **Sources Consulted**: `.kiro/specs/spot-registry/design.md`（SpotModels、SpotService、FeatureRegistry、LayoutRegistry、Database、AppFactory）
- **Findings**:
  - `app.spots.service.list_comparison_targets(session) -> list[SpotDTO]`（名前順）、`get_spot(session, spot_id) -> SpotDTO | None`
  - `SpotDTO`: `id, name, lat, lon, spot_type: SpotType, sea_bearing_deg: int(0〜359, 岸→海), memo, is_comparison_target, tide_station_override`。`frozen=True`
  - `SpotType`（`breakwater` / `rocky` / `surf`）と `label_ja`
  - `FeatureModule(name, routers, static_mounts, nav_items, attributions, startup_hooks, shutdown_hooks)` を `app/main.py` の `DEFAULT_FEATURES`（順序: spots → conditions → comparison）に追加して組み込む。`StartupHook = Callable[[FastAPI], Awaitable[None] | None]` はアプリを受け取り（セッションファクトリは `app.state.session_factory`）、`init_db` の後に実行される。終了処理は `ShutdownHook` / `shutdown_hooks`（クロススペックレビューで改訂）
  - `NavItem(label, href, order)`。spots は `order=10`
  - `get_session(request)` は FastAPI 依存（同期ジェネレーター）。`check_same_thread=False`
  - `base.html` は `{% block title %}` / `{% block head_extra %}` / `{% block content %}` を持ち、htmx 2.0.4 を全ページで読み込み、`app.core.layout.REQUIRED_ATTRIBUTIONS`（キー `osm` / `open_meteo` / `jma`）をフッターに常時表示する
  - `/` は `/spots` へリダイレクト（変更は spot-registry の `app_factory` の変更として調整する、と明記されている）
- **Implications**: 比較画面は `/compare` に置き、ナビは `order=20`。トップページの変更は本 spec では行わない

### 上流 marine-conditions の公開契約
- **Context**: 採点と表示に必要なフィールド、エラー、キャッシュの挙動を確認する
- **Sources Consulted**: `.kiro/specs/marine-conditions/design.md`（ConditionsSchemas、ConditionsService、ServiceProvider、AttributionCatalog、ConditionsCache）
- **Findings**:
  - `from app.conditions.service import ConditionsService`、`from app.conditions.dependencies import get_conditions_service`、DTO・列挙・`TIDE_PHASE_LABELS_JA`・`ConditionsQueryError` は `app.conditions.models` から（クロススペックレビューで `schemas` から改名）。`get_conditions_service(request)` は `app.state.conditions_service` を返し、生成・テーブル登録・HTTP クライアントの終了は `app/conditions/feature.py` の `CONDITIONS_FEATURE` が担う
  - `await get_conditions(*, lat, lon, start_date, end_date, tide_station_code=None) -> MarineConditions`。入力不正は `ConditionsQueryError(code=...)`、外部ソース障害は例外にならず `sources[].state` に現れる
  - 期間は `today <= start_date` かつ `end_date <= today + 3`（today は conditions 側の時計。既定は比較側と同じ `app.core.time.now_jst`。午前 0 時をまたぐと比較側の today とずれて `date_out_of_range` になりうるが、釣り場単位の失敗行として扱い再読み込みで解消する）
  - `HourlyConditions.time` は毎正時の aware datetime。欠けた時刻も行を持つ（値が `None`）
  - `DailyConditions`: `sunrise, sunset, moon_age_days, tide_phase: TidePhase | None, high_tides, low_tides: list[TideExtreme(time, tide_cm, estimated)]`
  - `MarineGridPoint(lat, lon, distance_km, is_far, far_threshold_km) | None`、`TideInfo(source: TideSource | None, datum, datum_label_ja, station, fallback_reason: TideFallbackReason | None)`
  - `SourceStatus(source: SourceKind, state: SourceState, fetched_at, is_stale, message)`。`sources` は FORECAST / MARINE / TIDE の順で常に 3 件
  - `attributions: list[Attribution(provider: "open_meteo" | "jma", text, url, license)]`（使ったソースのみ）
  - `TIDE_PHASE_LABELS_JA`、`TIDE_DATUM_LABELS_JA` を提供。天気コードの日本語ラベルと格子点警告・欠損の画面表現は spot-comparison の担当と明記
  - キャッシュは丸め座標と取得窓（today〜today+3）単位。予報 TTL 既定 2 時間
- **Implications**: 比較側は要求期間を常に「今日〜3 日後」に固定し、1 回の取得結果から選択日・前後日の満干を使う。`ConditionsQueryError` は日付の境界（深夜 0 時をまたいだ要求）でのみ起こり得るので、その釣り場の取得失敗として扱う

### Open-Meteo のレート制限と並行数
- **Context**: 複数釣り場の並行取得がレート制限（約 600 回/分、10,000 回/日）を侵さないこと
- **Sources Consulted**: roadmap / tech.md の制約、marine-conditions の design（1 地点あたり Forecast・Marine の 2 回、TTL 2 時間）
- **Findings**: 未キャッシュ時、1 釣り場につき Open-Meteo 2 回＋気象庁（年 1 回）。比較対象 15 件でも 30 回で、分あたり上限に遠く及ばない。キャッシュ命中時は外部呼び出しなし
- **Implications**: 比較側はセマフォで同時要求釣り場数を設定値（既定 4）に抑え、表示上限（既定 15 件）を設ける。リトライはしない（conditions 側方針と一致）

### WMO 天気コードと 16 方位
- **Context**: 天気コードの日本語表示名（spot-comparison の担当）と風向の表示
- **Sources Consulted**: Open-Meteo Forecast API ドキュメントの WMO Weather interpretation codes 表（0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99）
- **Findings**: Open-Meteo が返す天気コードは上記 28 値に限られる。未知コードは数値表示で十分
- **Implications**: 対応表を定数として持ち、テストで全 28 値を検証する

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| 純粋関数のコア＋薄い I/O 殻 | 採点・表示モデル組み立てを純粋関数、取得とルーターだけが I/O | 単体テストが容易、steering の「ドメインロジックは純粋関数」に一致 | ファイル数がやや増える | 採用 |
| ルーター内で直接組み立て | テンプレートに DTO を渡し Jinja で計算 | ファイルが少ない | テンプレートにロジックが漏れ、採点の検証が困難 | 不採用 |
| 比較結果の DB 保存 | 採点結果をテーブルに保存 | 再表示が速い | conditions のキャッシュと二重管理、鮮度不整合 | 不採用（毎回算出で十分速い） |

## Design Decisions

### Decision: 採点設定は TOML ファイル＋Pydantic 検証
- **Context**: 要件 9（運用者がしきい値・重みを編集、不正値は起動時エラーで項目名を示す）
- **Alternatives Considered**:
  1. 環境変数（pydantic-settings）— 帯域リストや種別ごとの重みのような入れ子構造を表しにくい
  2. YAML — PyYAML の追加依存が必要
  3. TOML（標準ライブラリ `tomllib`）— 追加依存なし、コメントを書ける
- **Selected Approach**: 同梱の既定ファイル `app/comparison/data/comparison_default.toml`。環境変数 `LETSFISHING_COMPARISON_CONFIG_PATH`（`LETSFISHING_<FEATURE>_` 接頭辞の規約）があればそのファイルを読む。Pydantic v2 モデル（`extra="forbid"`）で検証し、`ValidationError` の `loc` を `wind_speed.bands.1.upper_ms` 形式の項目名に変換した `ComparisonConfigError` を送出する。起動フックで 1 回読み、失敗すれば起動しない
- **Rationale**: 依存追加なし、構造を表現しやすく、人が読んで編集しやすい
- **Trade-offs**: 部分上書き（差分だけ書く）は非対応。運用者は既定ファイルを複製して編集する
- **Follow-up**: 既定ファイル自体が検証を通ることをテストで保証する

### Decision: 採点の数値モデル（基準点＋項目点の合計を 0〜100 に収める）
- **Context**: 要件 5、6.4（内訳の合計とスコアが一致し、丸めた場合はそれを示す）
- **Selected Approach**: 基準点（既定 50）＋各項目の整数点の合計を `raw_total` とし、`score = min(100, max(0, raw_total))`。項目点は「帯域表で引いた整数点」または「整数点 × 種別の重み」を四捨五入（half-up）した整数。重みは風向関係にのみ適用
- **Rationale**: 内訳を足すとスコアになるので、利用者が根拠を追える（参考値としての透明性）
- **Trade-offs**: 項目間の相互作用（例: 強風時の追い風の危険）は表現しない。風速項目の減点で吸収する

### Decision: 風向と海側の方位の関係
- **Context**: 要件 3.2、5.3〜5.5
- **Selected Approach**: `wind_direction_deg`（風が吹いてくる方位）と `sea_bearing_deg`（岸→海の方位）の角度差 `d = min(|a-b| mod 360, 360-(|a-b| mod 360))`（0〜180）。`d <= onshore_max_deg`（既定 45）→ 海から吹いてくる＝向かい風（オンショア、減点）、`d >= offshore_min_deg`（既定 135）→ 陸から吹いてくる＝追い風（オフショア、加点）、その間は横風（0 点）。風速が `min_wind_ms`（既定 2.0）未満なら判定は表示するが点は 0
- **Rationale**: 釣り人の「背中から吹く風」「正面から吹く風」の感覚と一致する

### Decision: 潮位はグラフを持たず、相対的な動きと基準面付きの値だけを表示
- **Context**: 要件 4（気象庁値と代替値を同じグラフに描かない、釣り場をまたぐ潮位比較をしない）
- **Alternatives Considered**: 釣り場ごとの小グラフ（行内 SVG）— 行ごとに基準面が異なり、縦に並ぶと比較されやすい
- **Selected Approach**: 一覧セルには「上げ / 下げ / 満潮付近 / 干潮付近」（満干時刻から算出する相対表示）、詳細には `tide_cm` と基準面ラベル。グラフは作らない
- **Rationale**: 要件を構造的に満たす最小の設計（グラフがなければ混在しない）

### Decision: 画面の枠を先に返し、一覧は htmx で遅延読み込み
- **Context**: 要件 11.1（取得を待たずに枠を表示）、2.7（再読み込みなしで切り替え、URL に反映）
- **Selected Approach**: `GET /compare` は枠と切り替え UI を返し、一覧領域が `hx-get="/compare/grid?..." hx-trigger="load"` で読み込む。切り替えリンクは `hx-get` ＋ `hx-push-url="/compare?..."`。詳細は `GET /compare/detail` を詳細パネルに差し込む。読み込み失敗は `htmx:responseError` / `htmx:sendError` を小さな JS で受けてエラーと再読み込みボタンを表示
- **Rationale**: SPA にしない（tech.md）。htmx 2.0.4 は共通レイアウトで既に読み込まれている

### Decision: 詳細表示は再取得（キャッシュ命中）で組み立てる
- **Context**: 要件 3.6、6.3
- **Alternatives Considered**: 一覧 HTML に全セルの詳細を埋め込む — 15 釣り場×24 列で HTML が肥大化する
- **Selected Approach**: `GET /compare/detail?spot_id&date&hour` が 1 釣り場分の `get_conditions` を呼ぶ（同じ窓なので conditions のキャッシュに命中する）
- **Trade-offs**: 一覧表示から TTL をまたぐと値が更新される可能性がある。詳細に取得時刻を出して吸収する

## Synthesis Outcomes
- **Generalization**: 風速・波高・降水の採点は同じ「上限値つき帯域表（昇順）＋上限超過点」で表せる。`BandTable` を 1 つ定義し、波高は種別ごとに 3 つ持つ
- **Build vs. Adopt**: 設定は `tomllib`＋Pydantic（既存スタック）。天気コード表・16 方位は自前の小さな定数表（ライブラリ不要）。グラフライブラリは採用しない（グラフ自体を作らない）
- **Simplification**: 採点結果の永続化、設定画面、ルール DSL、プラグイン式の採点項目は作らない。採点項目は列挙型で固定 7 種

## Risks & Mitigations
- 日付境界（23:59 に枠を表示し 0:00 以降に一覧を読む）で `ConditionsQueryError(date_out_of_range)` — 比較側は一覧要求ごとに「今日」を取り直し、それでも起きた場合は該当釣り場を取得失敗として表示（再読み込みで解消）
- 比較対象が多い場合の初回表示の遅さ（キャッシュ未命中で最大 10 秒/釣り場、並行 4）— 表示上限 15 件、読み込み中表示、2 回目以降はキャッシュ命中
- 採点の重みが実感と合わない — 設定ファイルで調整可能、根拠表示で利用者が補正できる
- marine-conditions の `SCHEMA_VERSION` 変更 — 比較側のテストで `MarineConditions` のフィールド使用箇所を固定データで検証し、メジャー版変更時に再確認する

## References
- `.kiro/specs/spot-registry/design.md` — SpotDTO、SpotService、FeatureModule、LayoutRegistry、base.html
- `.kiro/specs/marine-conditions/design.md` — MarineConditions、ConditionsService、get_conditions_service、潮回り対応表
- Open-Meteo Forecast API docs（WMO Weather interpretation codes）— 天気コード表
- Python `tomllib`（3.11+ 標準ライブラリ）— 設定ファイルの読み込み
- htmx 2.x `hx-push-url`、`htmx:responseError` / `htmx:sendError` イベント — 部分更新と失敗時表示
