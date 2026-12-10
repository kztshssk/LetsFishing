# Implementation Plan

> **前提**: 本機能の実装は spot-registry の共通基盤タスク（1.x: `pyproject.toml`、`app/core` の `features` / `db` / `layout` / `geo` / `time`、`app/main.py` のアプリ骨格と `DEFAULT_FEATURES`）の完了を前提とする。純粋ロジック（タスク 2）・パーサー（2.3、2.4）・外部取得クライアント（3.1、3.2）は DB や機能モジュールの仕組みに依存しないため並行して進められる（`app.core.geo` / `app.core.time` の定数・関数だけは参照する）。キャッシュ（3.3）以降は `Base`・`TZDateTime`・`build_engine` / `build_session_factory` / `init_db`、結線（5.1）は `FeatureModule` と `app.state.session_factory` が必要になる。

- [x] 1. 基盤: 共通基盤の確認、依存追加、公開 DTO と設定
- [x] 1.1 共通基盤の確認と、本機能のパッケージ骨格・テスト基盤を用意する
  - spot-registry の共通基盤が存在することを確認し、実際の名称を design と照合する: `app.core.features`（`FeatureModule` の `name` / `routers` / `static_mounts` / `nav_items` / `attributions` / `startup_hooks` / `shutdown_hooks`、`StartupHook` / `ShutdownHook`）、`app/main.py` の `DEFAULT_FEATURES`、`app.core.db`（`Base`、`TZDateTime`、`build_engine`、`build_session_factory`、`init_db`、`get_session`、`session_scope`。`SessionLocal` とモジュール大域のエンジンは存在しない）、起動時の `app.state.session_factory`、`app.core.layout.REQUIRED_ATTRIBUTIONS`（キー `open_meteo` / `jma`）、`app.core.geo`（`JAPAN_LAT_RANGE`、`JAPAN_LON_RANGE`、`TIDE_STATION_CODE_PATTERN`）、`app.core.time`（`JST`、`now_jst()`）。存在しない場合は DB・結線に依存するタスク（3.3 以降）を止め、spot-registry の基盤タスク完了を待つ
  - `pyproject.toml` で httpx を開発依存から実行時依存へ移し、実行時依存に astral 3.x を追加する（pydantic-settings が未記載なら追加）。開発依存に respx を追加する
  - 非同期テストは anyio の pytest プラグイン（`@pytest.mark.anyio`、バックエンドは asyncio に固定）を使い、pytest-asyncio は導入しない
  - 条件データパッケージとサブパッケージ（domain、parsing、clients、data）の骨格を作り、パーサー共通の形式不正エラーと取得失敗エラー（種別: タイムアウト、利用上限、HTTP ステータス、通信）を定義する
  - テスト共通部品として、固定時計（`app.core.time.JST`）、一時ファイル SQLite（`tmp_path` 上に `build_engine` / `build_session_factory` / `init_db` で作成。キャッシュ I/O が `anyio.to_thread` で別スレッドから行われるためインメモリは使わない）、HTTP モックルーター、サンプル観測地点 CSV を用意する
  - 完了状態: 条件データのテストディレクトリで pytest を実行すると、収集エラーなく 0 件以上のテストが通り、ネットワークへのアクセスがモックで遮断されている
  - _Requirements: 10.4_

- [x] 1.2 下流向けの公開 DTO・列挙・入力エラーを定義する
  - 時間別・日別の条件、満干、格子点、観測地点参照、潮汐情報、ソース状態、出典、結果全体、要求値のエコーを、design の型定義どおり不変モデルとして定義する
  - 潮回り・ソース種別・ソース状態・潮位ソース・基準面・地点選択方法・フォールバック理由の列挙と、潮回り・基準面の日本語ラベル表、形式の版（"1.0"）を定義する
  - DTO は `app/conditions/models.py` に置く。タイムゾーンなしの時刻を拒否する検証と、入力エラー（期間範囲外、期間順序不正、座標範囲外、地点コード形式不正）を表す例外を用意する
  - 完了状態: 単体テストで、naive な時刻を渡すと検証エラーになり、ラベル表がすべての列挙値を網羅し、結果モデルを JSON 化すると時刻が `+09:00` 付きで出力される
  - _Requirements: 1.2, 4.5, 10.1, 10.2, 10.3_

- [x] 1.3 設定と出典情報を定義する
  - 予報の保存期間（60〜180 分、既定 120）、許容古さ（既定 720 分）、潮位表の否定記録期間（既定 24 時間）、格子点警告距離（既定 5 km）、地点選択上限距離（既定 50 km）、タイムアウト（既定・上限 10 秒）、座標丸め桁（既定 2）、各取得先 URL、地点マスタのパス、User-Agent を環境変数（接頭辞 `LETSFISHING_CONDITIONS_`）から読める設定として定義する
  - 出典の文言・リンク・ライセンスは `app.core.layout.REQUIRED_ATTRIBUTIONS` のキー `open_meteo` / `jma` から写して出典定数（provider `open_meteo` / `jma`）を作る。本機能に文字列を重複定義しない。全出典の一覧取得と、使ったソースだけの出典抽出を用意する
  - 完了状態: 単体テストで、保存期間 30 分などの範囲外設定が検証エラーになり、`LETSFISHING_CONDITIONS_` 接頭辞の環境変数で値を上書きでき、全出典の一覧が Open-Meteo と気象庁の 2 件をこの順で返し、各項目が `REQUIRED_ATTRIBUTIONS` の該当項目と一致する（Open-Meteo は「Weather data by Open-Meteo.com」・CC BY 4.0、気象庁は「出典：気象庁ホームページ（潮位表）を加工して作成」・政府標準利用規約 2.0 を含む）
  - _Requirements: 3.3, 4.3, 7.2, 7.5, 7.6, 8.3, 9.2, 9.3, 9.4_

- [x] 2. コア: 純粋な算出・パース・地点解決
- [x] 2.1 (P) 距離計算・対象範囲判定・座標丸めと、日の出・日の入りの算出を実装する
  - 2 点間の大円距離（km）、日本周辺範囲（`app.core.geo` の `JAPAN_LAT_RANGE` / `JAPAN_LON_RANGE` を使い、数値を重複定義しない）の判定、指定桁での座標丸めを純粋関数で用意する
  - 指定座標・日付の日の出・日の入りを Asia/Tokyo の aware 時刻で返し、算出できない場合は該当値を「値なし」にする
  - 完了状態: 単体テストで、既知の 2 点間距離が許容誤差内に一致し、範囲境界の座標が正しく判定され、東京の既知日の日の出入りが公表値と数分以内で一致し、算出不能を模した場合に None が返る
  - _Boundary: GeoCalc, SunCalculator_
  - _Requirements: 1.5, 3.2, 4.2, 6.1, 6.4, 7.1_

- [x] 2.2 (P) 月齢と潮回りの算出を実装する
  - Meeus の朔計算で指定時刻直前の朔を求め、各日の JST 正午時点の月齢（日数）を算出する
  - design の潮回り対応表（月齢整数部 0〜29 → 大潮・中潮・小潮・長潮・若潮）を定数とモジュール説明に記載し、それを引いて潮回りを決める
  - 国立天文台が公表する 2026 年の朔の日時を数件フィクスチャにする
  - 完了状態: 単体テストで、朔の算出誤差が各フィクスチャに対し 10 分以内で、月齢整数部 0〜29 の全 30 値が対応表どおりの潮回りを返す
  - _Boundary: TidePhaseCalculator_
  - _Requirements: 6.2, 6.3, 6.5_

- [x] 2.3 (P) 気象庁潮位表の固定長パーサーを実装する
  - 1 行 136 文字を列位置で切り出し、0〜23 時の毎時潮位、YYMMDD、地点記号、満潮・干潮各 4 組（時刻・潮位）を読み取る。空白区切りでは分割しない
  - 空き枠（時刻 9999 / 潮位 999）を満干から除外し、毎時潮位の 999 を「値なし」にし、満干時刻を Asia/Tokyo の aware 時刻にする
  - 短い行、地点記号の不一致、数値化できない列を形式不正として扱う
  - 実データの断片（年末から年始の数日、空き枠を含む行、負の潮位を含む行）をフィクスチャとして置く
  - 完了状態: 単体テストで、フィクスチャから日付ごとの 24 時間値と満干が正しく得られ、空き枠が結果に現れず、不正行で形式不正エラーになる
  - _Boundary: JmaTideParser_
  - _Requirements: 1.2, 4.4, 4.6, 8.5_

- [x] 2.4 (P) Open-Meteo の気象予報・海洋予報の応答パーサーを実装する
  - 気象予報の応答から時刻と風速・風向・最大瞬間風速・降水量・天気コードの系列を、海洋予報の応答から格子点座標と波・うねり・海面高度（m を cm に換算）の系列を作る
  - ローカル時刻文字列に Asia/Tokyo を付与し、null を「値なし」にする
  - UTC オフセットの相違、時刻配列の欠落、配列長の不一致、風速単位が m/s でない応答を形式不正として扱う
  - null を含む気象予報・海洋予報の応答サンプルをフィクスチャとして置く
  - 完了状態: 単体テストで、フィクスチャから系列と格子点座標が得られ、null が None に、海面高度が cm に変換され、不正な応答で形式不正エラーになる
  - _Boundary: OpenMeteoParsers_
  - _Requirements: 1.2, 2.1, 2.3, 3.1, 3.2, 3.4, 5.1, 8.5_

- [x] 2.5 潮位ソースの決定とフォールバック時の満干推定を実装する
  - 要求日すべてが気象庁データで揃う場合だけ気象庁（潮位表基準面）を採用し、1 日でも欠ける場合は期間全体を海洋予報の海面高度（平均海面）に切り替え、どちらもなければ潮汐を欠損にする
  - フォールバック理由（地点なし、未掲載、取得失敗、形式不正、日付欠け）と基準面ラベルを潮汐情報に設定する
  - フォールバック時は取得窓全体の時間別系列の極大・極小から満干を推定し、要求日に入るものだけを推定値として返す
  - 完了状態: 単体テストで、全日揃い→気象庁、1 日欠け→期間全体が代替（両ソースの混在なし）、両方なし→欠損となり、推定満干はすべて推定フラグ付きになる
  - _Depends: 2.3, 2.4_
  - _Requirements: 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5_

- [x] 2.6 観測地点マスタと地点解決を実装する
  - 気象庁「潮位表 掲載地点一覧表」の全地点を、地点記号・地点名・10 進度の緯度経度の CSV として作成する（度分から変換）
  - 一覧表の入手には実装時に一度だけ気象庁サイトの閲覧が必要（テストはネットワークに出ない）。入手できない場合は主要地点だけで作成し、不足を記録する
  - CSV を読み込み（重複コード・欠損列は読み込みエラー）、上書きコードがあればそれを採用（マスタ外でも採用し属性は値なし）、なければ最寄り地点を選び、上限距離を超えたら「地点なし」とする
  - 完了状態: 単体テストで、サンプル CSV に対し上書き・最寄り・上限超過・マスタ外上書きの各ケースが期待どおりの地点参照と選択方法を返し、同梱 CSV が読み込みエラーなく全行読める
  - _Depends: 2.1_
  - _Requirements: 4.1, 4.2, 4.3, 4.7_

- [x] 3. 外部取得とキャッシュ
- [x] 3.1 (P) Open-Meteo の取得クライアントを実装する
  - 気象予報は 1 回の呼び出しで全気象変数を、海洋予報は 1 回の呼び出しで波・うねり・海面高度を、m/s・Asia/Tokyo・開始日・終了日を指定して取得し、本文を返す
  - 429 を利用上限、その他の非 200 を HTTP ステータス、タイムアウトと通信失敗をそれぞれの種別の取得失敗にする。タイムアウトは設定値（10 秒以内）、リトライなし、User-Agent 付き
  - 完了状態: HTTP モックによるテストで、送信クエリに必要なパラメータがすべて含まれ、1 回の取得で呼び出しが 1 回だけ発生し、429・500・タイムアウトがそれぞれの種別のエラーになる
  - _Boundary: OpenMeteoClient_
  - _Requirements: 2.1, 2.2, 3.1, 8.3, 10.4_

- [x] 3.2 (P) 気象庁潮位表の取得クライアントを実装する
  - 年と地点記号から潮位表 URL を組み立てて本文を取得し、404 は「存在しない」として区別して返す
  - その他の非 200、タイムアウト、通信失敗を取得失敗にする
  - 完了状態: HTTP モックによるテストで、200 で本文、404 で「存在しない」、500 とタイムアウトで種別付きの取得失敗が返る
  - _Boundary: JmaTideTableClient_
  - _Requirements: 4.4, 7.4, 8.3, 10.4_

- [x] 3.3 (P) キャッシュテーブル・読み書き・鮮度判定を実装する
  - 予報キャッシュ（ソース・丸め座標キー・取得窓・取得時刻・本文）と潮位表キャッシュ（地点・年・状態・取得時刻・本文）の 2 テーブルを `app/conditions/orm.py` に定義し、共通基盤の `Base` に登録する。取得時刻の列は `TZDateTime` を使う
  - セッションファクトリ（`sessionmaker`）を受け取るキャッシュで、同一キーの上書き保存と読み出しを実装し、取得時刻が aware で復元されることを確認する
  - 取得窓の包含と経過時間から「新鮮・許容期間内の古いデータ・使用不可」を判定する関数と、404 記録の有効判定を実装する
  - 完了状態: 一時ファイル SQLite のテストで、保存→別インスタンスからの読み出しで同じ内容が得られ、TTL 境界・許容古さ境界・窓非包含で判定が切り替わり、404 記録が 24 時間後に無効になる
  - _Boundary: ConditionsCache_
  - _Depends: 1.1_
  - _Requirements: 7.1, 7.3, 7.4, 7.5, 7.6, 7.7_

- [x] 4. 組み立てと公開サービス
- [x] 4.1 結果の組み立てを実装する
  - 期間の各日 0〜23 時の行を作り、気象・波・潮位の系列を時刻で突き合わせ、系列にない時刻は「値なし」にする
  - 日別に日の出入り・月齢・潮回り・満干を詰める。算出値は外部ソースの成否に関係なく必ず入れる
  - 格子点の距離と遠方フラグ、ソースごとの状態（取得時刻・古さ・理由）、使ったソースの出典、要求値のエコー、形式の版を設定する
  - 完了状態: 単体テストで、2 日間の要求に対し 48 行・2 日分が返り、格子点 6 km で遠方フラグが立ち、全ソース欠損でも日の出入りと潮回りが入り、出典が使ったソースだけになる
  - _Requirements: 1.1, 1.2, 2.1, 3.1, 3.2, 3.3, 6.5, 8.1, 8.4, 9.1, 10.3_

- [x] 4.2 公開サービスの入力検証と予報ロードを実装する
  - 外部呼び出しの前に、期間順序・期間範囲（今日〜3 日後、Asia/Tokyo。既定の時計は `app.core.time.now_jst`）・日本周辺範囲・地点コード形式（`app.core.geo.TIDE_STATION_CODE_PATTERN`）を検証し、該当する入力エラーを送出する
  - 気象予報・海洋予報を丸め座標と「今日〜3 日後」の取得窓で扱い、新鮮な保存があれば外部を呼ばず、なければ取得してパース成功時だけ保存し、失敗時は許容期間内の保存を古いデータとして使い、それもなければ欠損にする
  - キャッシュの読み書きはスレッドに逃がし、ソースの失敗を例外にせずロード結果に変換する
  - 完了状態: テストで、入力エラーの各ケースで外部呼び出しが 0 回になり、新鮮な保存がある 2 回目の要求で外部呼び出しが 0 回、取得失敗時に古い保存が古いデータ扱いで使われる
  - _Requirements: 1.3, 1.4, 1.5, 1.6, 1.7, 2.2, 7.1, 7.3, 7.6, 8.2, 8.3_

- [x] 4.3 公開サービスの潮位表ロードと全体の取得処理を完成させる
  - 地点を解決し、要求期間に含まれる年（1〜2 年）ごとに、保存済みの潮位表を使うか、404 記録が有効なら未掲載とし、なければ取得して成功・404 を保存する
  - 気象予報・海洋予報・潮位表の 3 ロードを並行実行し、潮位ソースを決定して結果を組み立てて返す。1 ソースの失敗が他に波及しないようにする
  - 外部呼び出しごとにソース・丸め座標・所要時間・結果種別を記録し、失敗は警告として記録する
  - 完了状態: テストで、同じ地点・年の潮位表への 2 回目の要求で外部呼び出しが発生せず、404 後 24 時間以内は再要求されず、全ソース失敗でも例外なく結果が返る
  - _Requirements: 1.1, 4.1, 4.2, 5.1, 7.4, 7.5, 8.2, 8.4_

- [x] 5. 統合と検証
- [x] 5.1 機能モジュールとしての結線と依存提供を実装する
  - `app/conditions/feature.py` に、`app.conditions.orm` をインポートしてキャッシュテーブルを登録し、`CONDITIONS_FEATURE = FeatureModule(name="conditions", startup_hooks=(init_conditions_service,), shutdown_hooks=(close_conditions_service,))` を定義する
  - 起動フックは設定・地点マスタ・アプリ単位の httpx 非同期クライアント・`ConditionsCache(app.state.session_factory)` を組み立て、サービスを `app.state.conditions_service` に置く。終了フックは httpx クライアントを閉じる。モジュール大域のシングルトンは持たない
  - FastAPI 依存 `get_conditions_service(request)` は `request.app.state.conditions_service` を返す
  - `app/main.py` の変更は `CONDITIONS_FEATURE` のインポート 1 行と `DEFAULT_FEATURES` への追加（順序 spots, conditions, comparison）だけにし、lifespan は直接編集しない
  - パッケージの公開物（DTO、サービス、出典一覧、入力エラー）を再エクスポートする
  - 完了状態: アプリを起動すると 2 つのキャッシュテーブルが SQLite に作成され、起動後に `app.state.conditions_service` が設定されてテストクライアント経由で依存を解決するとサービスが得られ、終了時に httpx クライアントが閉じられ、依存の差し替えで HTTP モックのサービスに置き換えられる
  - _Depends: 4.3（および spot-registry の共通基盤タスク 1.x）_
  - _Requirements: 7.7, 9.4, 10.4_

- [x] 5.2 HTTP モックと一時ファイル SQLite による結合テストを実装する
  - 正常系: 3 ソース成功で行数・日数・全ソース正常・両出典・形式の版を確認する
  - キャッシュ: 再要求で外部呼び出しなし、TTL 経過後の再取得、潮位表の地点・年あたり 1 回取得、404 記録期間中の再要求なしを確認する
  - 劣化: 気象予報のタイムアウトで他ソースは返り気象予報だけ欠損、許容期間内の保存値で古いデータ表示、全ソース失敗でも日の出入り・潮回りありを確認する
  - 年またぎ: 12/31〜1/1 の要求で 2 年分を取得し、翌年 404 なら期間全体が代替潮位になり理由が「未掲載」となることを確認する
  - 地点: 上書き指定・自動選択・上限距離超過によるフォールバックを確認する
  - 完了状態: 結合テストがすべてネットワークに出ずに通過する
  - _Requirements: 1.1, 2.1, 2.2, 3.1, 3.2, 3.3, 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 6.5, 7.1, 7.3, 7.4, 7.5, 7.6, 8.1, 8.2, 8.3, 8.4, 9.1_

- [x] 5.3 契約と境界の検査テストを実装する
  - 結果全体の JSON スキーマのスナップショットを保存し、形式の版を変えずにスキーマが変わったらテストが失敗するようにする
  - 条件データパッケージが釣り場・比較のパッケージをインポートしていないことを静的に検査する
  - 完了状態: スナップショットテストと境界検査テストが通過し、試しにフィールド名を変えるとスナップショットテストが失敗する
  - _Requirements: 1.7, 10.1, 10.2_

## Implementation Notes
- 1.1: pytest は `--import-mode=importlib`（tests/ に `__init__.py` がなく、`tests/spots/test_service.py` などと同名のテストファイルを置くため）。テスト同士の import は不可で、共有はフィクスチャ経由。`tests/conditions/conftest.py` の respx ルーターは autouse でネットワークを遮断する。`.gitignore` は `/data/`（`app/conditions/data/` は管理対象）。共通基盤の API は spot-registry の tasks.md の Implementation Notes を参照
- 1.2: 公開 DTO は `app/conditions/models.py`（frozen Pydantic）。日時フィールドは naive を拒否し、他のタイムゾーンは JST に変換する。`ConditionsQueryError(code, message)` は4種のコードだけを受け付ける。`__init__.py` での再エクスポートは 5.1 で行う
- 2.1: `round_coord` は Decimal の ROUND_HALF_UP で丸める。キャッシュキー `lat_key_e` / `lon_key_e` は必ず `round_coord` の結果から作る（例: `int(round(round_coord(lat, d) * 10**d))`）。生の座標に `round()` を直接かけるとキーがずれる（35.685 で 3568 と 3569）
- 2.3: 気象庁潮位表の満干時刻は、時 2 文字・分 2 文字をそれぞれ strip して整数にする（例: " 4 8" = 04:08）。design.md の「HHMM 全体を strip して int」は実データでは失敗するので、design への反映が必要。fixture は TK 2025/2026 の実データ 6 行（LF、各 136 文字）。`.gitattributes` で fixture の改行を固定すると安全（未対応）
- 2.4: `parse_forecast` / `parse_marine` は frozen dataclass（ForecastSeries / MarineSeries、各フィールドは tuple）を返す。`sea_level_cm` は m×100 を 0.1 cm に丸めた値。fixture は 2026-12-10 の実際の応答（35.62, 139.78）を 6 時間分に切り、4 か所を null にしたもの
- 2.5: `resolve_tide` の結果（TideResolution）では、`hourly_cm` は None の時刻を含まない。MISSING のとき `highs` / `lows` は空のマップなので、assembler は `.get(d, [])` / `.get(t)` で読む。満干の推定は取得期間全体で行い、要求日だけを残す
- 2.6: 同梱の観測地点マスタは気象庁「潮位表掲載地点一覧表（2026年）」の全 239 地点（度分を小数 4 桁の度に変換）。マスタを別の年版に差し替えるときは test_stations.py の件数（239）も直す。地点コードの形式チェックは registry ではなく service（4.2）で行う。読み込みエラーは StationMasterError(ValueError)
- 3.1: クライアントの変数一覧（`FORECAST_HOURLY_VARIABLES` / `MARINE_HOURLY_VARIABLES`）とパーサーの一覧（`FORECAST_VARIABLES` / `MARINE_VARIABLES`）は別々に定義している。片方を変えたらもう片方も合わせる。タイムアウトと User-Agent はリクエストごとに付ける
- 3.3: キャッシュのキーは `app.conditions.cache.coord_key(value, decimals)` で作る（round_coord を使う。service 4.2 はこれを使うこと）。`ConditionsCache` は同期 Session（session_scope）で動くので、async の service から呼ぶときは design に従ってスレッドに逃がす。404 の記録は TTL ちょうどで無効
- 4.1: 【設計の不足・未解決】要件 8.1 は潮汐ソースの取得時刻も求めているが、design の `JmaTideLoad` / `TideResolution` / `assemble` には気象庁潮位表の取得時刻を運ぶ経路がない。そのため、気象庁の潮位を使うときの TIDE の SourceStatus は `fetched_at=None`, `is_stale=False` になる。フォールバック潮位の場合は、海洋予報の fetched_at / is_stale を引き継ぐ。修正案は、JmaTideLoad と TideResolution に `fetched_at` を追加し、assembler がそれを使う形（2.5・4.1・4.3 にまたがる）。`assemble(query, dates, now, forecast, marine, tide, settings)` と `SourceLoad[T]` が service から渡す形
- 4.1 の設計の不足への対応（2026-12-11 にユーザーが決定）: 修正せず「既知の不足」として残す。気象庁の潮位を使うとき、TIDE の SourceStatus.fetched_at は None のままでよい。spot-comparison は TIDE の fetched_at が None の場合を想定して表示する
- 4.2: service には `validate_query(...)`（I/O なし）と `async load_forecasts(query, now)` があり、`get_conditions` は 4.3 で作る。4.3 では時計を1回だけ読み、validate_query を stations.resolve やキャッシュ I/O より前に呼ぶ。潮位表のロードは load_forecasts と同じタスクグループで並行実行する。補助メソッドの `_` 化は任意
- 4.3: `get_conditions(*, lat, lon, start_date, end_date, tide_station_code=None) -> MarineConditions` が完成した。ログは `app.conditions` ロガーに、外部呼び出し1回ごとに出す（成功は INFO、失敗は WARNING）。キャッシュ（DB）の例外は捕捉せず上に伝える（design の範囲内）
- 5.1: `DEFAULT_FEATURES = [SPOTS_FEATURE, CONDITIONS_FEATURE]`。起動フックは `app.state.conditions_service` と `app.state.conditions_http_client` を作る（ネットワークには出ない）。下流は `app.conditions.dependencies.get_conditions_service` を Depends で使い、テストでは dependency_overrides で差し替える
- 5.2: 全体を通す結合テストは `tests/conditions/test_integration.py`。時計は `app.conditions.feature.ConditionsService` を monkeypatch して partial(clock=...) で差し込む（feature に時計を渡す口はない）。予報・海洋の fixture は、テスト内で 2025-12-30 の取得期間に時刻をずらして使う
- 5.3: 結果のスキーマのスナップショットは `tests/conditions/fixtures/marine_conditions_schema_v{SCHEMA_VERSION}.json`。DTO の docstring（description）を変えただけでも失敗する。版を上げるか、同じ版のファイルを消してから `UPDATE_SCHEMA_SNAPSHOT=1` で作り直す（既存のファイルは上書きされない）
