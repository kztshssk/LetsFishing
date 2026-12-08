# Research & Design Decisions

## Summary
- **Feature**: `spot-registry`
- **Discovery Scope**: New Feature（グリーンフィールド。プロジェクト共通基盤を含むため full discovery を実施）
- **Key Findings**:
  - 既存コードはない（`.kiro/` と `.claude/` のみ）。本 spec が `app/core` を最初に作る。後続の marine-conditions / spot-comparison は並行して spec 化されるため、共通基盤には「機能モジュール登録」の拡張点を明示的に用意する必要がある
  - OSM 公式タイルサーバーの利用規約は、閲覧中以外のタイルの先読み（オフライン用ダウンロードを含む）を禁止し、帰属表示を必須とする。Leaflet の標準 TileLayer は表示範囲のタイルだけを取得するため、先読み系プラグインを使わなければ規約に沿う
  - ORM は SQLAlchemy 2.x（`DeclarativeBase` + `Mapped[]`）を採用する。境界をまたぐデータは別定義の Pydantic DTO にするという steering の方針と、SQLModel の「テーブルモデル＝スキーマ」の設計思想がぶつかるため

## Research Log

### OSM タイル利用規約
- **Context**: 要件 8.3、8.4（地図上の帰属表示、一括先読みの禁止）
- **Sources Consulted**: OSMF Tile Usage Policy（operations.osmfoundation.org/policies/tiles/）、OSMF Licence and Legal FAQ、OSM Wiki「Blocked tiles」
- **Findings**:
  - 一括ダウンロード＝ユーザーが閲覧しているタイル以外を先回りして取得すること。オフライン用の地域ダウンロード機能は明示的に禁止
  - 帰属表示は必須。最低限「© OpenStreetMap」相当の表記
  - 有効な User-Agent / Referer がない、帰属表示がないアプリはブロックされうる
- **Implications**: Leaflet の `L.tileLayer` を標準設定で使い、`attribution` に「© OpenStreetMap contributors」とリンクを設定する。タイルのキャッシュ・先読みプラグインは採用しない。ブラウザから直接タイルを取得する（サーバーでプロキシしない）ので Referer はブラウザが付与する

### ORM の選定（SQLAlchemy 2.x vs SQLModel）
- **Context**: tech.md で「spot-registry の design で確定する」とされている
- **Sources Consulted**: SQLAlchemy 2.0 ドキュメント（Declarative Mapping、What's New in 2.0）、sqlalchemy.org ダウンロードページ（2.0 系が安定版、2.1 系がリリース進行中）
- **Findings**:
  - SQLAlchemy 2.x は `DeclarativeBase` と `Mapped[...]` による型付きマッピングを標準とし、mypy/pyright と相性が良い
  - SQLModel はテーブル定義と Pydantic モデルを1クラスにまとめる。小規模では便利だが、ORM エンティティと境界 DTO を分ける本プロジェクトの方針では利点が薄い。また SQLAlchemy の上に乗るラッパーなので、TypeDecorator・イベントリスナー等の高度な使い方では結局 SQLAlchemy を直接使う
  - 2.0 系と 2.1 系の公開 API（DeclarativeBase、Mapped、select）は互換
- **Implications**: `sqlalchemy>=2.0,<2.2` を採用。共通 `Base` を `app/core/db.py` に置き、各機能が継承してテーブルを `Base.metadata` に登録する

### SQLite と timezone-aware datetime
- **Context**: steering「内部では timezone-aware な Asia/Tokyo の datetime」。SQLite には TZ 付き日時型がない
- **Findings**: SQLAlchemy の `DateTime(timezone=True)` は SQLite ではオフセットを保持しない。TypeDecorator で「保存時 UTC naive に変換、読込時 UTC→Asia/Tokyo aware に復元、naive の入力は拒否」とするのが定石
- **Implications**: `app/core/db.py` に `TZDateTime` を用意する。spots の `created_at` / `updated_at` で使い、marine-conditions のキャッシュ時刻でも再利用できる

### フロントエンド（Jinja2 + htmx + Leaflet）
- **Context**: 地図クリックによる位置・方位入力、一覧での部分更新
- **Findings**:
  - Starlette の `Jinja2Templates` は複数ディレクトリ（`directory=[...]`）を受け取れる。機能ごとに `app/<feature>/templates/<feature>/...` と名前空間を切れば衝突しない
  - htmx の `hx-confirm` で削除確認、`HX-Redirect` レスポンスヘッダーで削除後の一覧再読込ができる
  - 方位（初期方位）の算出は大圏の初期方位式 `atan2(sin Δλ cos φ2, cos φ1 sin φ2 − sin φ1 cos φ2 cos Δλ)` で十分（釣り場から数 km 以内のクリック）
- **Implications**: CDN（unpkg）から Leaflet 1.9.4 と htmx 2.0.4 をバージョン固定・SRI 付きで読み込む。地図操作の JS は `app/spots/static/spot_map.js` の1ファイルに閉じる

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| 機能パッケージ＋薄いレイヤー（router → service → ORM） | structure.md の feature-first 構成 | 小さく分かりやすい。境界が service に集約 | リポジトリ層がないため service が Session を直接使う | 採用。釣り場は単一集約でリポジトリ抽象は不要 |
| Hexagonal（ports & adapters） | ドメインを I/O から完全分離 | テスト容易 | CRUD 中心の本機能には過剰 | 不採用 |
| 共通基盤を各機能が直接編集 | main.py に各機能が個別にコードを書き足す | 仕組み不要 | 並行実装で衝突、責務が曖昧 | 不採用。`FeatureModule` 登録に置き換え |

## Design Decisions

### Decision: ORM に SQLAlchemy 2.x を採用
- **Context**: tech.md の未決事項。marine-conditions も同じ DB にテーブルを追加する
- **Alternatives Considered**:
  1. SQLModel — テーブルとスキーマを一体化
  2. SQLAlchemy 2.x — 型付き Declarative
- **Selected Approach**: SQLAlchemy 2.x（同期 API）。DTO は Pydantic v2 で別定義
- **Rationale**: 境界で ORM エンティティを渡さない方針と整合する。TypeDecorator（TZDateTime）や SQLite の PRAGMA 設定など、基盤として必要な機能を直接使える。単一 `Base.metadata` で複数機能のテーブルを一元的に作成できる
- **Trade-offs**: ORM クラスと DTO の二重定義が発生する（変換関数1つで吸収）
- **Follow-up**: 実装時に tech.md の Database 行を「SQLAlchemy 2.x」に同期する

### Decision: 同期 SQLAlchemy + SQLite ファイル
- **Context**: 少人数利用、書き込み頻度は低い
- **Selected Approach**: 同期 `Session`。FastAPI の同期依存関数・同期エンドポイントはスレッドプールで実行される。`check_same_thread=False`、接続時に `PRAGMA foreign_keys=ON`
- **Rationale**: aiosqlite を足すより単純。性能要件上の問題はない
- **Trade-offs**: 将来の高負荷には向かないが対象外

### Decision: スキーマ作成は `create_all`、マイグレーションツールは導入しない
- **Context**: 新規プロジェクトで既存データなし
- **Selected Approach**: 起動時に `Base.metadata.create_all()`（存在しないテーブルだけ作成）
- **Trade-offs**: 既存テーブルの列変更は自動反映されない。列変更が必要になった時点で Alembic 導入を検討する（Revalidation Trigger に記載）

### Decision: 機能モジュール登録（`FeatureModule`）による拡張点
- **Context**: marine-conditions が自分のテーブル・ルーター・出典を並行で追加する
- **Selected Approach**: 各機能が `app/<feature>/feature.py` に `FeatureModule`（ルーター、静的ファイル、ナビ項目、追加の出典、起動フック）を定義し、`app/main.py` の `DEFAULT_FEATURES` に1行追加するだけで組み込めるようにする。`feature.py` が自機能の ORM モジュールを import することで、テーブルが `Base.metadata` に登録される
- **Rationale**: 共通基盤のコードを各機能が書き換えずに済み、並行実装時の衝突が `DEFAULT_FEATURES` の1行に限定される
- **Trade-offs**: 小さな登録データ構造が1つ増える

### Decision: 出典はコアが必須3件を常時保持
- **Context**: steering で3つの出典を「常に表示」とされている。marine-conditions のコードがまだない段階でもフッターは完全である必要がある
- **Selected Approach**: `app/core/layout.py` に OSM / Open-Meteo / 気象庁の3件を `REQUIRED_ATTRIBUTIONS` として定義。機能は `FeatureModule.attributions` で追加でき、同じ `key` は重複表示しない
- **Rationale**: 表示の責任（フッター）は core、データ取得の責任は marine-conditions という分担を保ちつつ、表示漏れを防ぐ

### Decision: 潮位観測地点コードは形式のみ検証
- **Context**: 観測地点マスタは marine-conditions が所有する
- **Selected Approach**: 前後空白除去・英大文字化のうえ `^[A-Z0-9]{2}$` を満たすことだけを検証。空欄は「上書きなし（None）」
- **Rationale**: 気象庁潮位表の地点記号は英数字2文字。存在確認をすると spots → conditions の逆向き依存が生じる
- **Trade-offs**: 存在しないコードも保存できる。その場合の扱い（最寄り地点へのフォールバック等）は marine-conditions が決める

### Decision: 名前の一意性
- **Context**: 仲間と同じ一覧を見ながら相談するため、同名の釣り場は混乱のもと
- **Selected Approach**: 前後空白を除いた名前で一意。DB に UNIQUE 制約、service でも事前チェックして `DuplicateSpotNameError`

### Decision: 方位計算はブラウザ側 JS
- **Context**: 地図クリックで海側の点を指定し方位を求める（要件 3.4）
- **Alternatives**: (1) サーバーに問い合わせる htmx エンドポイント、(2) ブラウザ内の純粋関数
- **Selected Approach**: (2)。`spot_map.js` 内の純粋関数 `computeBearingDeg`。サーバーは受け取った整数値を検証するだけ
- **Trade-offs**: JS のテストは E2E（任意タスク）で検証する

## Synthesis Outcomes
- **Generalization**: 「出典」「ナビ項目」「テーブル」「ルーター」「起動処理」の追加は、どれも「機能をアプリに組み込む」の変種。`FeatureModule` 1つに一般化した。実装は本 spec が必要とする範囲（spots 1件の登録）に留める
- **Build vs Adopt**: 地図は Leaflet、部分更新は htmx、検証は Pydantic v2、設定は pydantic-settings を採用。方位計算・出典フッターは小さいので自作
- **Simplification**: リポジトリ層は作らない（service が Session を直接使う）。フラッシュメッセージ用のセッション機構は作らず、一覧画面のクエリパラメータ `notice`（固定キー）で通知する。JSON API は作らず、地図用データは一覧ページに埋め込む

## Risks & Mitigations
- `create_all` は列変更を反映しない — 列変更時に Alembic 導入を判断（Revalidation Trigger）
- `DEFAULT_FEATURES` の並行編集で衝突 — 1行追加のみに限定し、順序非依存にする
- CDN 障害で地図が表示されない — 版固定と SRI。オフライン配布は対象外（OSM 規約上もオフライン利用は不可）
- 同時編集の上書き（後勝ち） — 少人数利用で許容。削除済みの編集・削除は「見つからない」表示（要件 5.4、6.4）

## References
- [OSMF Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/) — 一括先読みの禁止と帰属表示
- [OSMF Licence and Legal FAQ](https://osmfoundation.org/wiki/Licence_and_Legal_FAQ) — 帰属表示の最低要件
- [OSM Wiki: Blocked tiles](https://wiki.openstreetmap.org/wiki/Blocked_tiles) — ブロック条件（User-Agent/Referer/帰属）
- [SQLAlchemy 2.0 Declarative Mapping](https://docs.sqlalchemy.org/en/20/orm/declarative_mapping.html) — `DeclarativeBase` と `Mapped`
- [SQLAlchemy What's New in 2.0](https://docs.sqlalchemy.org/en/20/changelog/whatsnew_20.html) — 型付き ORM
- [Get SQLAlchemy](https://www.sqlalchemy.org/download.html) — 2.0 / 2.1 系の状況
