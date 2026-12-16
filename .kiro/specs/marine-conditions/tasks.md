# 実装計画

- [x] 1. 基盤: モジュール、設定、保存領域、外部データの見本、公開 API
- [x] 1.1 conditions モジュールと設定値を用意する
  - `conditions` を `core` だけに依存するモジュールとして宣言し、`spots` に依存しないことを規約の検査で確かめる
  - 天文計算のライブラリ（commons-suncalc 3.x）を依存に加える
  - design の「ConditionsProperties」の表のキーと既定値を設定に置き、`@Validated` で起動時に検証する。組み立てのクラス（ConditionsConfig）を作って設定を有効にし、ユースケースに渡す素の Java の設定値（ConditionsSettings）に変える
  - 保存期間が 1〜3 時間の外、許容期間が保存期間以下、などの誤った設定でアプリの起動が失敗し、既定値では起動できることをテストで確かめられる
  - _Requirements: 1.7, 7.2, 8.3, 10.4_

- [x] 1.2 キャッシュと観測地点マスタの保存領域を作る
  - 予報のキャッシュと潮位表のキャッシュの表（V2）を、design の物理データモデルのとおりに作る
  - 観測地点マスタの表（V3）を作り、気象庁の 2026 年版の掲載地点一覧表の全地点を、地点記号・名称・緯度経度の度と分（一覧表の表記どおり）・元の年版で入れる
  - 一覧表から INSERT 文を作る手順と、翌年の版への更新の手順（SQL の例つき）を `docs/operations/tide-stations.md` に書く
  - Testcontainers のテストで、マイグレーションが通り、観測地点の件数が一覧表の地点数と一致し、地点記号が 2 文字で重複しないことを確かめられる
  - _Requirements: 4.7, 7.7_

- [x] 1.3 外部データの実物の見本を集める
  - Open-Meteo の気象予報と海洋予報に、日本の沿岸の地点で design の変数を付けて 1 回ずつ問い合わせ、応答の JSON をテスト用の見本として保存する
  - 気象庁の潮位表のテキストから、数日分（空き枠のある日を含む）の行を見本として保存する
  - 応答の形（変数が配列か、時刻の書式、格子点の座標の項目）と、潮位表の文字コードを research.md の「実装時に確かめること」に結果として書き足す
  - `src/test/resources/conditions/` に 3 種類の見本があり、以降のテストがネットワークに出ずに使える
  - _Requirements: 10.4_

- [x] 1.4 conditions の公開 API を定義する
  - 入力 port、要求、結果とそれを構成する record・列挙、業務例外を、design の契約どおりに定義する。数値の項目名に単位を含め、値なしは `null` で表す
  - 結果の形式の版（`"1"`）を定数として持つ
  - 列挙の値と潮回りの日本語の表記、業務例外のエラーコードを単体テストで確かめられる
  - _Requirements: 1.1, 1.2, 2.3, 3.4, 10.1, 10.2, 10.3_

- [x] 2. ドメイン
- [x] 2.1 (P) 要求の検証を作る
  - 期間の順序、今日〜3 日後の範囲、日本周辺の範囲、地点コードの形式を、design の順序とエラーコードで検証する。今日は引数で受け取る
  - 境界（今日・3 日後、昨日・4 日後、緯度経度の両端、`AB`・`A1` と `ab`・`A`・`ABC`）を単体テストで確かめられる
  - _Boundary: ConditionsQueryRule_
  - _Requirements: 1.3, 1.4, 1.5, 1.6_

- [x] 2.2 (P) 潮位表の解析と満干の推定を作る
  - 固定長のテキストを列の位置で切り出し、日ごとの毎時潮位 24 個と満干（最大 4 組、空き枠を除く）にする。形式の誤りは例外にする
  - 毎時の潮位の系列から、極大・極小で満干を推定する
  - 1.3 の実データの見本で解析結果が一覧の値と一致し、空き枠が含まれないこと、正弦波の系列で満干が推定されることを単体テストで確かめられる
  - _Boundary: TideTableParser, TideExtremaEstimator_
  - _Depends: 1.3_
  - _Requirements: 4.4, 4.6, 5.4_

- [x] 2.3 (P) 日の出・日の入り、月齢、潮回りを求める
  - commons-suncalc で、指定座標・日付の日の出・日の入り（算出できなければ値なし）と、その日の正午の直前の朔からの月齢を求める
  - 月齢と潮回りの対応表を 1 か所に持ち、同じ表を `docs/architecture/conditions-data-format.md` の潮回りの節として公開する
  - 東京の既知の日の出・日の入りとの差が 2 分以内、既知の朔の日の月齢が 0〜1、月齢 0〜29.9 の全区間で潮回りが文書の表と一致することを単体テストで確かめられる
  - _Boundary: SunMoonCalculator, TidePhaseTable_
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

- [x] 2.4 (P) 距離の計算と最寄りの観測地点の選択を作る
  - 2 点間の大圏距離（km）と、上限距離つきの最寄りの観測地点の選択を作る。観測地点は度・分から度に換算した座標を持つ
  - 既知の 2 点の距離、上限 50 km の境界、度分の換算（45°24′ → 45.4）を単体テストで確かめられる
  - _Boundary: GeoDistance, NearestStationSelector, TideStation_
  - _Requirements: 3.2, 4.2, 4.3_

- [x] 2.5 (P) 予報の系列と取得の窓を作る
  - 気象と海洋予報の時間別の系列（海洋予報は格子点の座標と海面高度を含む）、今日〜3 日後の取得の窓、0.01 度に丸めた保存のキー、予報の種類を作る
  - 窓が要求の期間を含むかどうかの判定と、座標の丸めを単体テストで確かめられる
  - _Boundary: WeatherSeries, MarineSeries, ForecastWindow, ForecastKey, ForecastKind_
  - _Requirements: 7.1_

- [x] 2.6 結果の組み立てを作る
  - 期間内の各日 0〜23 時の時刻の軸に、気象・波・潮位の値を並べ、系列にない時刻は値なしにする
  - design の「潮汐の決め方」で潮位のソースを決め（全日そろうときだけ気象庁、そうでなければ代替、どちらもなければ欠損）、基準面・観測地点・選ばれ方・理由を付ける。代替のときは満干を推定し、その印を付ける
  - 格子点の距離で遠方の警告を立て、ソースごとの取得状態と、使ったソースだけの出典を付ける
  - 単体テストで、時間別が「日数 × 24」件、一部の日だけ潮位表がそろうと代替になり混ざらない、すべて欠損でも算出値は入る、出典が使ったソースに限られることを確かめられる
  - _Depends: 1.4, 2.2, 2.3, 2.4, 2.5_
  - _Requirements: 1.1, 1.2, 2.3, 3.2, 3.3, 3.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5, 8.1, 8.4, 9.1, 9.2, 9.3_

- [x] 3. アプリケーション: 取得の方針とユースケース
- [x] 3.1 出力 port と受け渡しの型を定義する
  - 気象・海洋予報・潮位表の取得、予報と潮位表のキャッシュ、観測地点マスタの出力 port を design の契約どおりに定義する。キャッシュの port の Javadoc に「DB の失敗は例外にせず、読み出しは なし、書き込みは何もしない」約束を書く
  - 取得の結果（取得できた／できなかった）、保存した予報・潮位表、系列と取得状態の組、潮汐の材料の型を定義する
  - テスト用に、各出力 port のメモリ上のフェイクを用意する
  - フェイクを使ってコンパイルが通り、取得の結果の両方の場合を扱わないとコンパイルできないことを確かめられる
  - _Requirements: 8.2, 10.4_

- [x] 3.2 予報の取得の方針を作る
  - design の「予報の取得の方針」の図のとおりに、保存期間内の保存結果、控える期間、外部からの取得と保存、失敗の記録、許容期間内の古い結果（期間の一部しか含まない場合を含む）、値なしを扱う。429 の `Retry-After` を控える期間に反映する
  - フェイクを使った単体テストで、保存期間内は取得しない、期間切れで取り直す、失敗で古い結果を `stale` で返す、控える期間内は取得しない、保存結果がなければ欠損になることを確かめられる
  - _Requirements: 7.1, 7.2, 7.3, 7.6, 8.1_

- [x] 3.3 潮位表の取得の方針を作る
  - 観測地点を決め（指定はマスタになくても使う、なければ上限距離つきの最寄り）、期間に必要な年の潮位表を、保存結果・掲載なしの記録・控える期間・外部からの取得の順に得て解析する。404 は掲載なしとして記録する
  - フェイクを使った単体テストで、地点・年ごとに 1 回だけ取得する、掲載なしの記録の 24 時間は問い合わせない、年をまたぐ期間で 2 年分を使う、指定の地点が選ばれ方に表れることを確かめられる
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 7.4, 7.5_

- [x] 3.4 条件データのユースケースを作る
  - `Clock` の今日で要求を検証し、気象・海洋・潮位表の取得を仮想スレッドで並行に行い、結果を組み立てる。出典の一覧も返す
  - フェイクを使った単体テストで、1 つのソースの失敗でも他のソースの値と状態が返る、すべて失敗しても算出値と全欠損の結果になる、検証に通らなければ業務例外になる、釣り場の情報を使わないことを確かめられる
  - _Depends: 2.1, 2.6, 3.2, 3.3_
  - _Requirements: 1.1, 1.7, 6.5, 8.2, 8.4, 9.4_

- [x] 4. 外部 API のアダプタ
- [x] 4.1 外部 API の共通部分と気象予報のクライアントを作る
  - 組み立てのクラスに、接続と読み取りの時間切れ（設定値）を付けた外部 API 用の `RestClient` を用意する
  - 技術の例外と HTTP ステータスを取得の問題（時間切れ、利用上限、障害、形式の誤り）に変える共通部分と、WARN・INFO のログを作る
  - 気象予報を 1 回の呼び出しで全変数まとめて取り、系列に変える。値なしはそのまま保つ
  - `MockRestServiceServer` と 1.3 の見本で、要求のパラメータ、正常な変換、5xx・429・時間切れ・壊れた JSON・配列の長さの不一致がそれぞれの問題になることを確かめられる
  - _Depends: 1.1, 1.3, 3.1_
  - _Requirements: 2.1, 2.2, 2.3, 8.3, 8.5, 10.4_

- [x] 4.2 海洋予報のクライアントを作る
  - 波・うねりと海面高度を 1 回の呼び出しで取り、応答の格子点の座標とともに系列に変える。値なしはそのまま保つ
  - `MockRestServiceServer` と見本で、格子点の座標の取り出し、全時刻が値なしの応答の扱い、失敗の分類を確かめられる
  - _Requirements: 3.1, 3.2, 3.4, 8.5_

- [x] 4.3 気象庁の潮位表のクライアントを作る
  - 年・地点のテキストを取り、200 は本文、404 は掲載なし、それ以外は失敗として返す
  - `MockRestServiceServer` と見本で、URL、本文の受け取り、404 と 5xx の扱いを確かめられる
  - _Requirements: 4.4, 8.5_

- [x] 5. 永続化のアダプタ
- [x] 5.1 (P) 予報のキャッシュのアダプタを作る
  - 系列を JSON の文字列にして保存・読み出しし、失敗の時刻と次に問い合わせてよい時刻を記録する。読めない JSON は保存結果なしとして扱う
  - DB の失敗は WARN を 1 回出して、読み出しは なし、書き込みは何もしないにする
  - Testcontainers のテストで、保存・読み出し・上書き・失敗の記録と、アプリのコンテキストを起動し直しても保存結果を読めることを確かめられる。DB の失敗の扱いはリポジトリのモックで確かめられる
  - _Boundary: ForecastCacheAdapter, SeriesJson_
  - _Depends: 1.2, 2.5, 3.1_
  - _Requirements: 7.1, 7.7, 8.2_

- [x] 5.2 潮位表のキャッシュと観測地点マスタのアダプタを作る
  - 潮位表の本文・掲載なし・失敗を時刻とともに保存・読み出しする。観測地点マスタを読み、度・分を度に換算して返す
  - DB の失敗は WARN を 1 回出して、出力 port の約束に変える
  - Testcontainers のテストで、保存と読み出し、掲載なしの記録、再起動後の読み出し、観測地点の数件（稚内 WN など）の座標が一覧表と一致することを確かめられる
  - _Depends: 1.2, 2.4, 3.1_
  - _Requirements: 4.7, 7.4, 7.5, 7.7_

- [x] 6. 組み立てと文書
- [x] 6.1 conditions を組み立て、アプリ全体で動かす
  - ユースケースと取得の方針を Bean として生成し、外部 API のクライアントとキャッシュのアダプタを出力 port に結び付ける
  - アプリ全体を起動するテストで、外部 API を `MockRestServiceServer`（または設定の接続先）で差し替えた状態で、条件データが返ること、外部が失敗しても欠損として返ること、2 回目の要求が外部に問い合わせず保存結果から返ることを確かめる
  - 規約の検査（モジュール、ヘキサゴナル）を含む `./gradlew test` がすべて通る
  - _Depends: 3.4, 4.3, 5.1, 5.2_
  - _Requirements: 1.1, 1.7, 7.1, 7.7, 8.2, 8.4, 10.4_

- [x] 6.2 条件データの形式の文書と構成図を仕上げる
  - `docs/architecture/conditions-data-format.md` に、結果の形式（版 1）、項目ごとの単位、値なしの表し方、取得状態と問題の意味、潮位の基準面の違いを書き、2.3 の潮回りの表と合わせる
  - `docs/architecture/data-model.md` の ER 図に conditions の 3 つの表を足し、`./gradlew architectureDocs` で構成図を生成し直す
  - tech.md に天文計算のライブラリを記す
  - 文書の項目名と公開 API の record の項目名が一致し、生成し直した図に `conditions` と `core` への依存が描かれている
  - _Requirements: 6.3, 10.1, 10.2_

## Implementation Notes
- Testcontainers のテストには Docker が要る。この環境では Rancher Desktop を起動してから `./gradlew test` を流す（1.1）
- `ConditionsSettings` は業務の 6 値だけを持つ。時間切れと接続先 URL は `ConditionsProperties` から直接読み、6.1 で RestClient とアダプタの組み立てに使う（1.1）
- 観測地点マスタは気象庁 2026 年版の一覧表の 239 地点（design の「約 200 件」は概数。最終検証で「約 240 件」に直す）。度・分から度への換算の確認は 5.2 で行う（1.2）
- 外部データの見本（`src/test/resources/conditions/`）には `null` がない。値なしの扱いは 4.1・4.2 のテストの中で作る応答で確かめる。潮位表は ASCII・136 文字の固定長、空き枠は時刻 9999・潮位 999（1.3）
- conditions の公開型 19 個は名前付きインターフェース `conditions::query` に入れた。spot-comparison は `allowedDependencies` に `"conditions::query"` を書く。名前なしのインターフェースも公開されたまま残る。最終検証で design.md「境界の約束」に `conditions::query` を記す（1.4）
- 「3 日後」の上限は `ConditionsQueryRule.MAX_DAYS_AHEAD`（パッケージ内）にある。2.5 の `ForecastWindow` はこれを参照し、値を二重に持たない（2.1）
- `TideExtremaEstimator.estimate(LocalDate firstDate, List<@Nullable Double>)` は系列の両端を極値にしない。2.6 は 1 日ずつでなく期間全体の系列を 1 回で渡す（日の境目の満干を落とさないため）。1 日 4 回を超えたら遅い時刻を除く。最終検証で design のシグネチャを実装に合わせる（2.2）
- `TidePhaseTableTest` は `docs/architecture/conditions-data-format.md` の「## 潮回り」の節の表（`| 0, 1, 2 | 大潮 |` の形）を読んで照合する。6.2 で文書に節を足すときは、この見出しと表の形を保つ（2.3）
- 距離は `GeoDistance.distanceKm`（球、R=6371 km）を使う。2.6 の WaveGrid の距離もこれで求める。最寄りの観測地点は上限ちょうどを含み、同じ距離なら地点記号の昇順。指定の地点に名称・座標・距離を付けるのは `TideStation.toRef`（3.3）（2.4）
- design の `CachedForecastSource.get(ForecastWindow)` は要求の期間を受け取らず、「保存した 4 日分が要求の期間をすべて含むか」「一部だけ含む古い結果は含まれる日だけ使う」を判定できない。3.1 で get に要求の期間（from, to）を足し、判定には `ForecastWindow.covers(from, to)` を使う。前日に保存した窓でも covers は真になりうるので、3.2 で covers で判定するか windowStart == 今日で判定するかを決める。最終検証で design を実装に合わせる（2.5）
- domain は application に依存できないので、組み立ての入力型は domain の `ConditionsAssembler.Forecast<T>(series, status)` と `ConditionsAssembler.TideTables(station, selection, years, unavailableReason, fetchedAt)` にした。3.1 では application に同じ型を二重に作らず、`CachedForecastSource`・`TideTableSource` はこれらを返す（必要なら design の名前 `SourcedSeries`・`TideTableResult` で domain の独立したファイルに出す）。最終検証で design の型の置き場所を直す（2.6）
- 警告距離は `new ConditionsAssembler(settings.waveGridWarningDistanceKm())` で渡す。日の出入り・月齢・潮回りは assembler の中で計算するので、3.4 の Service では計算しない。出典は `SourceAttributions.ALL` を 3.4 の `attributions()` で使う（2.6）
- 代替の潮位は m × 100 を 0.1 cm に丸める。満干の推定には期間の前後 1 日も含めて渡す。FALLBACK の取得時刻と古さは海洋予報から取る。理由がなければ、地点なしは NO_STATION_NEARBY、地点ありは INCOMPLETE_TABLE。0.1 cm の丸めは 6.2 の形式の文書に書く（2.6）
- 2.6 の入れ子の型は design の名前で domain の独立したファイル `SourcedSeries<T>`・`TideTableResult` に出した。`ConditionsAssembler.assemble(query, SourcedSeries<WeatherSeries>, SourcedSeries<MarineSeries>, TideTableResult)`（3.1）
- design のエラー処理の表（マスタの読み出し失敗 → 代替、理由 UPSTREAM_ERROR）と port `TideStationRepository.findAll()`（DB の失敗 → 空の一覧）が食い違う。3.3 で `findAll` の戻り値を失敗と区別できる形（例: `Optional<List<TideStation>>`、空なら DB の失敗）に変え、要件 5.2 の理由を正確にする。5.2 のアダプタもそれに合わせる（3.1）
- `InMemoryForecastCache`（テストのフェイク）はスレッドセーフでない。3.4 で気象と海洋を仮想スレッドから並行に取得するテストの前に同期化する（3.1）
- 最終検証で同期する: error-handling.md のコード例の `FailureReason` を design の `SourceProblem` に、design の SourcedSeries・TideTableResult の置き場所を application から domain に（3.1）
- `CachedForecastSource` は static ファクトリ `weather(fetcher, cache, settings, clock)`・`marine(...)` で作る（design の public コンストラクタから変更。`ForecastCache` が型ごとの find/save を持つため）。`get(window, from, to)` の window は呼び出し元が今日から作る。保存結果の判定は covers（前日の窓でも期間を含めば使う）。古い結果は常に stale=true、期間と重ならなければ MISSING、期間ちょうどで期間切れ。古いキャッシュで代用したときのログは出さない（WARN はクライアントで 1 回）。最終検証で design のシグネチャを合わせる（3.2）
- 予報のキャッシュの保存は失敗の記録を消さない（フェイクと同じ意味）。5.1 のアダプタもこれに合わせる（3.2）
- `TideStationRepository.findAll()` は `Optional<List<TideStation>>`（空なら DB の失敗、`Optional.of(List.of())` は空のマスタ）。`findByCode` は区別しない（指定の地点はマスタになくても使うため）。5.2 のアダプタはこの形で作る。`TideTableSource(fetcher, cache, stations, settings, clock)`・`get(location, @Nullable stationCode, from, to)`。fetchedAt は使えた年の最も古い時刻、理由は最初に得られなかった年のもの（3.3）
- 潮位表の形式の誤り（解析の失敗・別の年の本文）はアダプタでは見つけられないので、`TideTableSource` で MALFORMED_RESPONSE として失敗を記録し、SLF4J の WARN を 1 回出す。最終検証で design の「出力 port」の `findAll` と、error-handling.md の「外部ソースの障害は出力アダプタで WARN」の例外を同期する（3.3）
- `MarineConditionsService(weatherSource, marineSource, tideSource, settings, clock)`。6.1 はこの形で組み立てる。`@Transactional` は付けない。取得の方針が投げた想定外の例外（バグ）は欠損にせずそのまま上げる（ERROR は共通ハンドラで 1 回）。呼び出し元の MDC（requestId）を取得の仮想スレッドに引き継ぐ。最終検証で design の責務に書き足す（3.4）
- Service は待ち時間の上限を持たず、外部 API のクライアントの時間切れに頼る。4.1・6.1 で、読み取りの時間切れが応答の本文の受け取りまで含めて 10 秒で打ち切るか、接続と読み取りが積み重ならないかを確かめる。潮位表が年をまたいで 2 年分を順に取ると最悪で約 20 秒になりうる点は、最終検証で design の「約 10 秒」との整合を判断する（3.4）
- 時間切れは確認済み: Spring 7 の `JdkClientHttpRequest` は `sendAsync` の直後から 1 つのタイマーで数え、接続から本文の受け取りまで含めて `http-timeout` で打ち切る（積み重ならない）。本文の途中の時間切れは IOException になるので、`ExternalCall` は経過時間が `http-timeout` 以上の失敗も TIMEOUT にする（4.1）
- 外部 API の共通部分は `adapter/out/external` の `ExternalCall`（1 回の GET、計時、FetchResult、WARN/INFO を 1 回）・`ExternalFailures`（分類、Retry-After）・`OpenMeteoParsing`（4.2 で再利用）。今の `ExternalCall.get` は 2xx 以外をすべて失敗にするので、4.3 で 404（掲載なし）を扱えるよう拡張する。最終検証で design のファイル構成に `ExternalCall`・`OpenMeteoParsing` を足す（4.1）
- `conditionsRestClient` は型 `RestClient` の Bean。6.1 では名前か修飾子で注入する。JDK の `HttpClient` は Bean でなく close されない（daemon スレッドなので実害は小さい）（4.1）
- 海洋予報の全時刻が値なしの応答は Fetched（格子点と全項目 null の系列）。格子点の座標の欠落・範囲外は MALFORMED_RESPONSE（最終検証で design の失敗の分類に足す）。`OpenMeteoMarineClient` は座標の文字列化に `OpenMeteoWeatherClient.plain` を借りている。4.3 か最終検証で `OpenMeteoParsing` へ移す（4.2）
- `ExternalCall.get` に、想定内のステータスを値に変える `expectedStatus` を取るオーバーロードを足した（既存の get は `status -> null`）。潮位表の 404 は NotPublished と INFO 1 回。潮位表の 429 の Retry-After は port に入れ物がないので使わない。`plain` は `OpenMeteoParsing` に移した。`JmaTideTableClient` の `@Nullable Optional<String>`（3 状態）は private の sealed か record に直してよい（任意）（4.3）
- 永続化アダプタは DB の失敗として `DataAccessException | TransactionException` を捕まえる（接続できないときは `CannotCreateTransactionException` になるため）。5.2 も同じにする。最終検証で design の「永続化アダプタ」に書き足す。書き込みは PostgreSQL のネイティブ upsert で列ごとに上書きする（5.1）
- `SeriesJson` は厳しい設定（未知・欠けた項目は読めない）。系列の record に項目を足すと既存のキャッシュは一度取り直しになる。6.2 か最終検証で運用上の帰結を書く。アダプタは `@Component` で自動登録されるので、6.1 で `ForecastCache` の Bean を二重に作らない（5.1）
- 潮位表のキャッシュの upsert は状態・時刻・本文の 3 列を常に上書きする（port の Javadoc とフェイクどおり）。同時の取得や DB の一時的な失敗が重なると、有効な本文が FAILED・NOT_PUBLISHED で消えうるが、控える期間のあとに取り直せば戻る。守るなら「既存が FOUND で新しい状態が FOUND でなければ更新しない」条件を足す（任意）。`TideTableCacheAdapter`・`TideStationAdapter` は `@Component` なので 6.1 で二重に作らない（5.2）
- 結合テスト `ConditionsApplicationIntegrationTest` は、外部 API を MockRestServiceServer でなくテスト内のループバック HTTP サーバーに差し替える（本番と同じ時間切れ付きの `conditionsRestClient` と設定の接続先を通すため）。最終検証で design の「テスト戦略」の記述を合わせる（6.1）
- `ConditionsDataFormatDocumentTest` は公開 API の型・項目・列挙値が形式の文書のどこかに現れるかを確かめる（どの表かまでは見ない）。Gradle の `test` は docs を入力に宣言していないので、文書だけを変えたときは `--rerun` で流す。入力に足すかは最終検証で判断する（6.2）
