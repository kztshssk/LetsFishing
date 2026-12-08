# Research & Design Decisions

## Summary
- **Feature**: `marine-conditions`
- **Discovery Scope**: New Feature / Complex Integration（外部ソース3種＋計算値＋永続キャッシュ。既存コードなし）
- **Key Findings**:
  - Open-Meteo Forecast / Marine はどちらも `timezone=Asia/Tokyo` 指定でローカル時刻（オフセットなしの ISO 文字列）の時間別配列を返し、欠損は `null`。Marine は実際に使った格子点の `latitude` / `longitude` を応答に含めるため、格子点距離はこの値から算出できる
  - 気象庁潮位表テキストは 1 行 136 文字の固定長で、年単位・地点単位のファイル。空き枠は `9999`/`999`。掲載のない地点・年は 404 になるため、404 はフォールバックの正常な契機として扱う
  - 潮回りは公式 API がないため、月齢（JST 正午）から慣用表で決める。月齢は Meeus の朔計算で求め、外部ライブラリを増やさない

## Research Log

### Open-Meteo Forecast API
- **Context**: 時間別の風・降水・天気の取得（要件 2）
- **Sources Consulted**: Open-Meteo Forecast API ドキュメント（https://open-meteo.com/en/docs）。記憶ベース。実装時に再確認する
- **Findings**:
  - エンドポイント: `https://api.open-meteo.com/v1/forecast`
  - 主なパラメータ: `latitude`, `longitude`, `hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code`, `wind_speed_unit=ms`, `timezone=Asia/Tokyo`, `start_date`, `end_date`（`YYYY-MM-DD`）
  - 応答: `latitude`, `longitude`, `utc_offset_seconds`(=32400), `hourly.time`（`"2026-12-08T00:00"` 形式のローカル時刻）, 各変数の配列（欠損は `null`）, `hourly_units`
  - `wind_direction_10m` は風が吹いてくる方位（気象の慣例）。`weather_code` は WMO 天気コード
  - 無料枠は非商用・約 10,000 回/日、5,000 回/時、600 回/分。超過時は HTTP 429
- **Implications**: 1 地点 1 回の呼び出しで全変数を取得できる（要件 2.2）。時刻は `utc_offset_seconds` を確認したうえで `ZoneInfo("Asia/Tokyo")` を付与する

### Open-Meteo Marine API
- **Context**: 時間別の波・うねり、潮位フォールバック（要件 3, 5）
- **Sources Consulted**: Open-Meteo Marine Weather API ドキュメント（https://open-meteo.com/en/docs/marine-weather-api）。記憶ベース
- **Findings**:
  - エンドポイント: `https://marine-api.open-meteo.com/v1/marine`
  - 変数: `wave_height`, `wave_direction`, `wave_period`, `swell_wave_height`, `swell_wave_direction`, `swell_wave_period`, `sea_level_height_msl`（いずれも m / 度 / 秒）
  - 格子は約 8 km（モデルにより異なる）。海の格子セルが選ばれ、応答の `latitude`/`longitude` が実際の格子点
  - `sea_level_height_msl` は平均海面基準の海面高度（潮汐＋その他の成分のモデル値）。沿岸の精度は限定的
- **Implications**: 潮位フォールバック用の値も同じ Marine 呼び出しで取得し、追加の呼び出しを不要にする。格子点距離は指定座標（丸め前）とのハバーサイン距離で求める

### 気象庁 潮位表テキスト
- **Context**: 主となる潮汐データ（要件 4）
- **Sources Consulted**: brief.md に記載された仕様、気象庁「潮位表 掲載地点一覧表」ページ（https://www.data.jma.go.jp/kaiyou/db/tide/suisan/station.php）
- **Findings**:
  - URL: `https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt/<YYYY>/<STN>.txt`
  - 1 行 = 1 日。136 文字固定長（改行除く）
    - 1〜72 列: 0〜23 時の毎時潮位（3 文字×24、cm、負値あり、右詰め空白埋め）
    - 73〜78 列: 年月日 YYMMDD（各 2 文字、空白埋め）
    - 79〜80 列: 地点記号（2 文字）
    - 81〜108 列: 満潮 4 組（時刻 HHMM 4 文字＋潮位 3 文字）
    - 109〜136 列: 干潮 4 組（同形式）
    - 空き枠: 時刻 `9999`、潮位 `999`
  - 潮位は潮位表基準面からの cm。平均海面ではない
  - 地点は年によって増減する。掲載のない地点・年のファイルは 404
  - 翌年分のファイルが公開されるまでの期間（年末）は、翌年の日付を含む期間で 404 になり得る
- **Implications**: 空白区切りではなく列位置で切り出す純粋関数のパーサーにする。年をまたぐ期間では 2 ファイルを取得する。404 は「存在しない」として短期の否定キャッシュを持つ

### 潮回り（月齢と潮名）
- **Context**: 要件 6.2, 6.3
- **Sources Consulted**: 一般的な旧暦日ベースの潮名表（大潮: 旧暦 1〜3・14〜17・29〜30 日 等）、Jean Meeus『Astronomical Algorithms』第 49 章（朔の計算）
- **Findings**:
  - 公式な潮名の判定 API はない。慣用表は旧暦日（≒ 正午月齢＋1）で定義されることが多い
  - Meeus の朔計算は平均朔に摂動補正を加えるもので、誤差は数分程度。月齢の日単位の判定には十分
- **Implications**: 月齢（JST 正午時点、朔からの経過日数）の整数部 0〜29 に対する対応表を design.md に明記し、その表をそのまま実装する

### 日の出・日の入り
- **Context**: 要件 6.1, 6.4
- **Sources Consulted**: astral 3.x ドキュメント（`astral.sun.sun(observer, date, tzinfo)`）
- **Findings**: `Observer(latitude, longitude)` と `tzinfo=ZoneInfo("Asia/Tokyo")` で当日の sunrise/sunset を返す。太陽が昇らない・沈まない場合は `ValueError`
- **Implications**: `ValueError` を捕捉して `None` にする。日本では通常発生しないが要件 6.4 を満たす

### 観測地点マスタ
- **Context**: 要件 4.2, 4.7
- **Findings**: 掲載地点一覧は地点記号・地点名・緯度経度（度分）を持つ。年ごとに増減する
- **Implications**: アプリに同梱する CSV（code, name, lat, lon を 10 進度）として保持し、運用者が差し替えて再起動すれば反映される。DB テーブルにはしない（更新頻度が年 1 回程度で、ファイル差し替えで十分）

## Architecture Pattern Evaluation

| Option | Description | Strengths | Risks / Limitations | Notes |
|--------|-------------|-----------|---------------------|-------|
| サービス層＋注入可能クライアント＋純粋関数の正規化 | 1 つの公開サービスがクライアント・キャッシュ・計算を組み立てる | steering の「公開サービスが唯一の入口」「純粋関数」に一致。テストでクライアントを差し替えやすい | サービスが調停役として大きくなりやすい | 正規化・潮汐判定を純粋関数へ切り出して抑える（採用） |
| ソースごとのプロバイダを抽象インターフェース化 | Weather/Wave/Tide プロバイダの Protocol を定義し複数実装 | 将来のソース追加に強い | 現状は各 1 実装で抽象が過剰 | Simplification により不採用 |
| バックグラウンドで定期取得 | スケジューラで予報を先読み | 応答が速い | 登録地点すべてを取得しレート制限に近づく。釣り場一覧へ依存してしまう | 境界違反（spots への依存）のため不採用 |

## Design Decisions

### Decision: キャッシュは生の応答本文を保存し、読み出し時にパースする
- **Context**: 要件 7。パーサーの修正や DTO 変更時にもキャッシュを捨てずに済むようにしたい
- **Alternatives Considered**:
  1. 正規化済み DTO を JSON で保存
  2. 生の応答本文（JSON / テキスト）を保存
- **Selected Approach**: 2。予報は `(source, 丸め緯度, 丸め経度)` 単位、潮位表は `(地点, 年)` 単位で保存
- **Rationale**: パースは安価。保存形式が DTO 版に依存しない
- **Trade-offs**: 毎回パースのコスト（数 KB で無視できる）
- **Follow-up**: 形式不正の保存データは欠損扱いにし、次回は再取得する

### Decision: 予報は常に「今日〜3 日後」の窓で取得する
- **Context**: 要求期間は 1〜4 日の任意範囲。期間ごとにキャッシュすると命中率が落ちる
- **Selected Approach**: 取得は常に今日（JST）〜3 日後の 4 日分。保存エントリに窓の開始日・終了日を持ち、要求期間を包含し TTL 内なら命中
- **Rationale**: 1 地点 1 回の呼び出しで全期間をまかなえる（要件 2.2, 7.1）
- **Trade-offs**: 1 日分だけ必要な場合も 4 日分取得する（応答サイズは小さい）

### Decision: 座標は小数第 2 位（約 1 km）に丸めてキャッシュキーと問い合わせに使う
- **Context**: 要件 7.1「近接した座標を同一とみなす」
- **Selected Approach**: 丸め桁は設定値（既定 2）。外部への問い合わせも丸めた座標で行い、キャッシュと実問い合わせを一致させる。格子点距離・最寄り地点の計算は丸め前の座標を使う
- **Rationale**: 予報格子（数 km〜）より十分細かく、値への影響はない

### Decision: 潮位ソースは結果単位で 1 つに決める
- **Context**: 要件 5.3。年をまたぐ期間で一方の年だけ気象庁データが取れる場合がある
- **Selected Approach**: 要求期間の全日が気象庁データで揃うときだけ `jma`。1 日でも欠けると期間全体を `open_meteo` にする
- **Rationale**: 基準面の異なる値が同じ表・グラフに混ざるのを構造的に防ぐ
- **Trade-offs**: 年末に翌年分が未公開だと、期間全体がフォールバックになる

### Decision: フォールバック時の満干は時間別系列の極値から推定する
- **Context**: 要件 5.4。spot-comparison は満干の前後で採点する
- **Selected Approach**: 取得窓全体（4 日分）の時間別系列から局所極大・極小を求め、要求日に入るものを `estimated=True` で返す
- **Trade-offs**: 時刻の分解能は 1 時間

### Decision: 月齢は Meeus の朔計算を自前実装する（Build）
- **Context**: 要件 6.2
- **Alternatives Considered**: 1. `ephem` / `skyfield`（依存追加・天体暦ファイル）、2. astral の `moon.phase`（0〜27.99 の独自尺度で月齢ではない）、3. 平均朔望月による近似（誤差 ±0.5 日超）、4. Meeus 第 49 章の実装
- **Selected Approach**: 4。純粋関数として実装し、国立天文台公表の朔の日時をフィクスチャにして検証する
- **Rationale**: 依存を増やさず、日単位の判定に十分な精度

### Decision: 観測地点マスタは同梱 CSV
- **Context**: 要件 4.7
- **Selected Approach**: `app/conditions/data/tide_stations.csv` をプロセス内で一度読み込み、メモリ上で最寄り検索。パスは設定で変更可能
- **Rationale**: 年 1 回程度の更新で十分。DB テーブルとシード処理を持つより単純

### Decision: 同期の SQLite 操作はスレッドに逃がす
- **Context**: サービスは httpx の非同期クライアントで 3 ソースを並行取得する。キャッシュは SQLAlchemy の同期セッション
- **Selected Approach**: キャッシュの読み書きを `anyio.to_thread.run_sync` で実行する
- **Rationale**: イベントループを塞がない。FastAPI が依存する anyio だけで済む
- **Follow-up**: 別スレッドから接続するため、テストはインメモリではなく一時ファイルの SQLite を使う。非同期テストも anyio の pytest プラグインに統一し、pytest-asyncio は使わない

### Decision: 共通基盤への接続は機能モジュール（FeatureModule）の起動・終了フックで行う（仕様間レビューでの合意）
- **Context**: 当初案はモジュール大域のサービス・httpx クライアントと、`app/main.py` の lifespan を直接編集して終了処理を呼ぶ方式だった。spot-registry が `app.core.features.FeatureModule` と `app.state.session_factory` を用意し、`SessionLocal` やモジュール大域のエンジンを持たない方針になった
- **Selected Approach**: `app/conditions/feature.py` の `CONDITIONS_FEATURE` が起動フックでサービス一式（設定・地点マスタ・アプリ単位の httpx クライアント・`ConditionsCache(app.state.session_factory)`）を組み立てて `app.state.conditions_service` に置き、終了フックでクライアントを閉じる。`get_conditions_service(request)` はそれを返す。出典文言は `app.core.layout.REQUIRED_ATTRIBUTIONS`、座標範囲・地点コード形式は `app.core.geo`、時計は `app.core.time.now_jst` を使い、日時列は `TZDateTime`、環境変数接頭辞は `LETSFISHING_CONDITIONS_` とする。モジュール名は `models.py`（公開 DTO）と `orm.py`（ORM）に揃える
- **Rationale**: アプリごとに寿命が閉じ、テストで複数アプリを作っても状態が漏れない。`app/main.py` の変更が 1 行のインポートと `DEFAULT_FEATURES` への追加に収まる。出典文言・定数の重複定義をなくす

## Synthesis Outcomes
- **Generalization**: Forecast と Marine の取得は「Open-Meteo 系の時間別 JSON を窓単位で取得・保存・パース」という同じ問題。キャッシュ方針（TTL・許容古さ・窓包含判定）を共通の `get_or_fetch_forecast_like` 手順として 1 か所に置き、パーサーだけをソースごとに持つ
- **Build vs Adopt**: 日の出入りは astral を採用。HTTP は httpx、テストのモックは respx を採用。月齢は Build（上記）。固定長パースは標準ライブラリのスライスで十分
- **Simplification**: ソース抽象インターフェース、観測地点の DB テーブル、バックグラウンド取得、HTTP エンドポイント（デバッグ用 API）を設けない。リトライは行わず、キャッシュと許容古さで吸収する

## Risks & Mitigations
- 年末に翌年の潮位表が未公開 — 期間全体がフォールバックになることを取得状態と理由（`dates_not_covered` / `station_not_published`）で明示する
- Open-Meteo のレート制限（429） — 予報キャッシュ（既定 2 時間）と許容古さ（既定 12 時間）で吸収。リトライしない
- 同一地点への同時要求で二重取得 — 少人数利用のため許容。問題化したら地点キー単位のロックを追加する
- 観測地点マスタの陳腐化 — 404 をフォールバック契機として扱い、運用者が CSV を差し替える
- spot-registry の共通基盤（`app.core` の `features` / `db` / `layout` / `geo` / `time`）への依存 — 名称は仕様間レビューで合意済み。実装は spot-registry の基盤タスク（1.x）の完了を前提とし、タスク 1.1 で実際の名称を照合する（Revalidation Trigger）

## References
- [Open-Meteo Forecast API](https://open-meteo.com/en/docs) — 時間別気象変数と単位指定
- [Open-Meteo Marine Weather API](https://open-meteo.com/en/docs/marine-weather-api) — 波・うねり・海面高度
- [Open-Meteo Terms / Licence](https://open-meteo.com/en/license) — CC BY 4.0、非商用の無料枠
- [気象庁 潮位表](https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php) — 潮位表テキストと掲載地点
- [政府標準利用規約 2.0](https://www.digital.go.jp/resources/open_data/public_data_license_v2.0) — 出典表示の文言
- [astral documentation](https://astral.readthedocs.io/) — 日の出・日の入り
- Jean Meeus, Astronomical Algorithms, 2nd ed., Chapter 49 — 朔の計算
