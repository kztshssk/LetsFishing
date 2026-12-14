# 実装計画

- [ ] 1. 基盤: プロジェクト、ローカル環境、テストの土台
- [x] 1.1 Gradle プロジェクトの骨格とビルドの設定を作る
  - Gradle Wrapper、Kotlin DSL のビルド、Java 25 の toolchain、Spring Boot 4.1.x と Spring Modulith 2.1.x の依存を用意する
  - 画面（Thymeleaf、htmx と Leaflet の WebJars、`webjars-locator-lite`）、永続化（Spring Data JPA、Flyway、PostgreSQL）、検証、Actuator、jMolecules、テスト（JUnit 5、AssertJ、Testcontainers、ArchUnit）の依存を入れる。Spring Security は入れない
  - Spotless（palantir-java-format、使っていない import の削除、ワイルドカード import の禁止）を設定する
  - `gradlew` を LF、`*.bat` を CRLF に固定する `.gitattributes` と、Gradle の出力を無視する設定を用意する
  - 起動クラスだけのアプリで `./gradlew spotlessCheck` とコンパイルが通る
  - _Requirements: 8.8_

- [x] 1.2 ローカルの PostgreSQL、プロファイル、初期スキーマを用意する
  - Docker Compose で PostgreSQL 17 を名前付きボリューム付きで定義し、`local` プロファイルで `bootRun` と同時に起動させる
  - 共通・`local`・`prod` の設定を design の「設定」の表のとおりに置く（`open-in-view` 無効、`ddl-auto=validate`、相対リダイレクト、graceful shutdown、ヘルスプローブ、エラー詳細を出さない、本番は環境変数の DB 接続と JSON のログ）
  - 釣り場テーブルを作る最初のマイグレーションを、design の物理データモデル（一意の名前、方位と種別の CHECK）のとおりに書く
  - 空の DB で `./gradlew bootRun` すると釣り場テーブルができ、アプリを止めて再び起動してもテーブルとデータが残る
  - _Requirements: 8.5, 8.6_

- [x] 1.3 テストの土台と規約の検査を用意する
  - Testcontainers の PostgreSQL 17 をサービス接続として使う共通のテスト設定を用意する
  - `core` を開いたモジュール、`spots` を `core` だけに依存するモジュールとして宣言する
  - Spring Modulith の検証と、jMolecules + ArchUnit によるヘキサゴナルの向き、`domain` と `application` が Spring・JPA に依存しないこと、他モジュールの型を `adapter/out/<モジュール名>` だけで使うことの検査を書く
  - `./gradlew test` で規約の検査とアプリのコンテキストの起動が通る
  - _Requirements: 8.5_

- [ ] 2. core の共通基盤
- [x] 2.1 共有の値と業務例外の基底を作る
  - 時刻の基準（Asia/Tokyo）、緯度・経度の値（地球上の範囲だけを守る）、エラーコード付きの業務例外の基底を、Spring に依存しない形で用意する
  - Asia/Tokyo の `Clock` を Bean として提供する
  - 緯度・経度の範囲外を拒否する単体テストが通る
  - _Requirements: 8.10_

- [x] 2.2 共通レイアウト、ナビゲーション、出典表示、トップページを作る
  - 題名・本文・画面ごとのスクリプトを受け取る共通レイアウトに、アプリ名とナビゲーションのヘッダー、3つの出典のフッター（OSM、Open-Meteo と CC BY 4.0 のリンク、気象庁の出典の文言）を置く
  - 各モジュールが登録したナビゲーションの項目を並び順で集める仕組みを作り、レイアウトから参照する
  - `/` を設定値（既定は `/spots`）へ相対リダイレクトする。ログインや利用者登録の画面は持たない
  - 共通のスタイルと htmx の読み込みをレイアウトに入れる
  - テストで、登録したナビゲーションの項目と3つの出典が画面に出ること、`/` が `/spots` へリダイレクトすることを確かめられる
  - _Requirements: 8.1, 8.2, 8.7, 8.8, 8.10_

- [x] 2.3 エラーの共通処理と要求 ID を作る
  - 要求 ID（`X-Amzn-Trace-Id` か新しい ID）をログの MDC と要求の属性に入れるフィルタを作る
  - 想定外の例外を ERROR で1回だけ記録し、通常の要求には要求 ID だけを示す 5xx の画面、htmx の要求にはエラーの部分 HTML を返す共通のハンドラを作る。Spring MVC の 4xx の例外は既定の処理に任せる
  - 存在しない画面では、共通レイアウトの中に「ページが見つかりません」とトップへの導線を出す
  - htmx の応答の扱い（204 は差し替えない、2xx・404・409・422 は差し替える、5xx はエラーとして差し替える）と、通信の失敗の表示を共通のスクリプトにする
  - テストで、存在しない URL が共通レイアウトの 404 になり、想定外の例外が要求 ID だけを示す 5xx になることを確かめられる
  - _Requirements: 8.9_

- [ ] 3. spots の公開 API、ドメイン、ユースケース
- [x] 3.1 spots の公開 API を定義する
  - 読み取りと書き込みの入力 port、識別子、種別（`breakwater`・`rocky`・`surf` と日本語の表記）、読み取り結果、登録・編集の入力、入力の上限と範囲の定数、業務例外（見つからない、名前の重複）、保存先の障害の例外を、design の契約どおりに定義する
  - 読み取りの入力 port、読み取り結果、識別子、種別を名前付きインターフェース `query` に含める
  - 種別が3つの識別子と日本語の表記を持つことと、識別子の文字列の読み取りを単体テストで確かめられる
  - _Requirements: 1.4, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

- [x] 3.2 釣り場の集約と値オブジェクトを作る
  - 名前（全角を含む前後の空白を除き、コードポイントで 1〜50 文字）、海側の方位（0〜359）、観測地点コード（英数字 2 文字を英大文字に揃え、実在は確かめない）を値オブジェクトにする
  - 登録・編集では業務ルール（日本周辺の範囲、メモ 1000 文字以下を含む）を検査し、DB からの復元では構造上の制約だけを検査する2つの生成の経路を作る
  - 名前順（日本語の照合、同じ名前は識別子の順）の比較を作る
  - 境界値（緯度 20・46、経度 122・154、名前 50・51 文字、メモ 1000・1001 文字）、全角スペースの除去、英大文字への揃え、復元では範囲外も読めることを単体テストで確かめられる
  - _Requirements: 1.7, 2.1, 2.4, 2.6, 2.7, 2.8, 2.10, 3.1, 4.1_

- [x] 3.3 保存先の出力 port と読み取りのユースケースを作る
  - 釣り場の保存先の出力 port を design の契約どおりに定義し、テスト用のメモリ上のフェイクを用意する
  - 全件を名前順で返す、比較対象だけを同じ順で返す、識別子で1件を返す（なければ「該当なし」）読み取りのユースケースを実装する
  - フェイクを使った単体テストで、並び順、比較対象の絞り込み、該当なしの返し方、返したリストを変更できないことを確かめられる
  - _Requirements: 4.1, 7.1, 7.2, 7.3, 7.4, 7.7_

- [x] 3.4 書き込みのユースケースを作る
  - 登録・編集・比較対象の切り替え・削除と、名前の使用可否の判定を、1回の呼び出しを1つのトランザクションとして実装する
  - 名前の重複（編集では自分を除く）を業務例外にし、存在しない識別子の編集・切り替え・削除を「見つからない」業務例外にする
  - メモが空白だけなら未入力、観測地点コードが空なら上書きの解除として保存する
  - フェイクを使った単体テストで、重複の検出、自分の名前を重複にしないこと、上書きの解除、見つからない場合の例外を確かめられる
  - _Requirements: 1.6, 1.7, 2.2, 4.5, 5.3, 5.4, 5.5, 6.2, 6.4_

- [ ] 4. spots のアダプタ
- [x] 4.1 (P) 釣り場の永続化アダプタを作る
  - JPA のエンティティとリポジトリで釣り場テーブルを読み書きし、出力 port を実装する。読み出した行は復元の経路でドメインに戻す
  - 保存は SQL をすぐに流し、名前の一意制約の違反を重複の業務例外に、その他の保存の失敗を保存先の障害の例外に変える
  - Testcontainers のテストで、空の DB へのマイグレーション、保存・上書き・削除・名前の存在確認（自分を除く）、同じ名前の2件目が重複の業務例外になること、アプリのコンテキストを2回起動しても保存した釣り場を読めることを確かめられる
  - _Boundary: SpotPersistenceAdapter_
  - _Requirements: 1.8, 2.2, 4.6, 8.5, 8.6_

- [x] 4.2 (P) 釣り場の一覧画面を作る
  - 全件を名前順に、名前・種別（日本語）・方位・比較対象かどうか・観測地点コード（あれば）の表で表示する
  - 0件のときは釣り場がない旨と新規登録への導線を出す
  - 地図に渡すマーカーの情報（識別子、名前、緯度・経度、種別の表記、方位、編集画面のパス）を JSON にし、HTML のエスケープが効く属性に入れる
  - 削除後などの告知（削除した、見つからなかった）を列挙で受け取って表示し、知らない値は無視する
  - `@WebMvcTest` で、名前順と日本語の種別、0件の案内、告知の表示、名前に `<script>` を含んでもエスケープされることを確かめられる
  - _Boundary: SpotListController_
  - _Requirements: 4.1, 4.4, 4.6_

- [x] 4.3 比較対象の切り替えと削除を作る
  - 一覧の各行で、比較対象フラグを画面全体を読み直さずに切り替え、その行の表示だけを部分 HTML で更新する
  - 一覧の各行と編集画面に削除の操作を置き、ブラウザの確認ダイアログで同意したときだけ削除の要求を送る。削除後は一覧へ移り「削除しました」を表示する
  - 対象がないとき、切り替えは同じ場所に「見つかりません」と再読み込みの操作を出し、削除は一覧へ移って「見つかりませんでした」を表示する
  - spots の業務例外と不正な識別子を 404 の画面か部分 HTML に変える例外ハンドラを作る
  - `@WebMvcTest` で、切り替えの部分 HTML、削除の `HX-Redirect`、対象がないときの応答を確かめられる
  - _Requirements: 4.5, 5.4, 6.1, 6.2, 6.3, 6.4_

- [x] 4.4 登録・編集フォームの表示と入力の検証を作る
  - 新規と編集で共通のフォーム（名前、緯度・経度、種別の3つの選択肢、方位と説明・例、メモ、比較対象、観測地点コード）を作る。新規の比較対象の初期値は有効、編集は現在の値を入れる
  - 名前と観測地点コードの前後の空白を `strip()` で除き、空を未入力にする。文字数はコードポイントで数える
  - 入力の誤りがあるときも名前の使用可否をユースケースに問い合わせ、重複を含むすべての項目のエラーを 422 で、入力した値（緯度・経度・方位を含む）を保ったまま表示する。緯度・経度のエラーは地図の近くにまとめて出す
  - 存在しない釣り場の編集画面は、見つからない旨と一覧への導線を 404 で表示する
  - `@WebMvcTest` で、複数の項目の誤りと重複が同時に示され値が残ること、種別の3つの選択肢、比較対象の初期値、方位の説明、存在しない釣り場の 404 を確かめられる
  - _Requirements: 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 3.2, 5.1, 5.4_

- [x] 4.5 フォームの保存と保存の失敗の扱いを作る
  - 検証を通った入力で登録・編集を行い、成功したら一覧へ `303` で相対リダイレクトする
  - 保存のときの重複の業務例外は、名前欄のエラーとして 422 で再表示する
  - 保存先の障害の例外は、ERROR を1回記録し、「保存できませんでした」と入力した値を保ったまま 503 で再表示する
  - `@WebMvcTest` で、保存後のリダイレクト、観測地点コードの空欄で上書きが解除される呼び出し、保存の失敗での 503 とメッセージと入力値を確かめられる
  - _Requirements: 1.3, 1.6, 1.7, 1.8, 2.2, 5.2, 5.3_

- [ ] 5. spots の組み立てと境界の確認
- [x] 5.1 spots を組み立て、アプリとして動かす
  - ナビゲーションに「釣り場」を登録する（ユースケースの Bean の生成は、画面のコントローラーがアプリ全体の起動に必要とするため 4.2 で先に行った）
  - 名前付きインターフェース `query` に含まれる型が読み取りの入力 port・読み取り結果・識別子・種別の4つだけであることを、モジュールの検査に加える
  - `core` 以外のすべてのモジュールが `allowedDependencies` を明示し、`spots` への依存は `spots::query` だけであることを、モジュールの検査に加える（名前なしの直下の型が公開されたまま残るため）
  - アプリ全体の起動で、書き込みのユースケースの Bean にトランザクションの代理が付いていることを確かめる
  - アプリ全体を起動するテストで、一覧・新規・編集の各画面に共通のヘッダー（釣り場へのリンク）と3つの出典が出ることを確かめる
  - `./gradlew bootRun` で、ブラウザから釣り場を登録・編集・削除でき、規約の検査を含む `./gradlew test` がすべて通る
  - _Depends: 2.2, 4.1, 4.5_
  - _Requirements: 4.6, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 8.1, 8.2, 8.10_

- [x] 5.2 モジュール構成の図をコードから生成する
  - Spring Modulith の `Documenter` で、全モジュールの依存の図、モジュールごとの図、Application Module Canvas を `docs/architecture/generated/` に書き出すテストを作る。通常の `./gradlew test` では実行しない
  - 生成した PlantUML を、Gradle の中で PlantUML を使って SVG に変換する（外部の描画サーバーは使わない）。生成と変換を `./gradlew architectureDocs` にまとめる
  - 生成物をコミットし、`docs/architecture/modules.md` から生成した図を参照できるようにする
  - `./gradlew architectureDocs` を2回続けて実行しても `docs/architecture/generated/` に差分が出ず、生成した SVG に `core` と `spots` のモジュールと依存の向きが描かれている
  - _Depends: 5.1_
  - _Requirements: 7.1, 8.10_

- [ ] 6. ブラウザの地図
- [x] 6.1 地図の共通部品を作り、一覧画面に地図を出す
  - OSM の標準のタイル（表示範囲に必要な分だけ取得し、先読みはしない）と「© OpenStreetMap contributors」の出典を持つ地図を作る共通の部品を作る
  - 日本全体（緯度 20〜46、経度 122〜154）を表示する機能を持たせる
  - Leaflet を地図のある画面だけで読み込み、一覧画面に地図を置く
  - `bootRun` で、釣り場が0件の一覧画面に日本全体の地図と OSM の出典が表示される
  - _Requirements: 4.4, 8.3, 8.4_

- [x] 6.2 登録・編集フォームの地図操作を作る
  - 2点間の方位を整数度（0〜359）で求める純粋な関数を作る
  - フォームの値から地図の状態を作り、再表示や編集でもマーカーと方位の矢印を元の位置と向きで描く
  - 地図のクリックでマーカーを置き、ドラッグで動かし、緯度・経度の欄を更新する。緯度・経度の欄を直接変えたときもマーカーを動かす
  - 方位の欄の値に合わせて矢印を描き直し、範囲外なら消す。方位指定のモードでは、地図のクリックで方位を求めて欄に入れ、位置が未指定なら案内を出して方位を変えない
  - 地図の状態（マーカーの有無、矢印の角度、案内の表示）を DOM の `data-*` 属性にも反映する
  - `bootRun` で、地図のクリックとドラッグで緯度・経度が入り、方位の入力や地図での指定に合わせて矢印が向きを変える
  - _Depends: 4.4_
  - _Requirements: 1.1, 1.2, 2.9, 3.1, 3.3, 3.4, 3.5, 5.1_

- [x] 6.3 (P) 一覧画面の地図にマーカーとポップアップを出す
  - 埋め込んだ JSON からすべての釣り場にマーカーを置き、全マーカーが収まる範囲（1件ならその地点を拡大）を表示する
  - マーカーを選ぶと、名前・種別・方位と編集画面へのリンクを、HTML として解釈しない方法で組み立てたポップアップに出す
  - 地図の状態（マーカーの数）を DOM の `data-*` 属性にも反映する
  - `bootRun` で、登録済みの全釣り場のマーカーが地図に収まり、マーカーを選ぶとポップアップから編集画面へ移れる
  - 6.2 とは別のファイルだけを扱うので並行できる。地図の共通部品（6.1）が前提
  - _Boundary: spot-list-map.js_
  - _Depends: 4.2, 6.1_
  - _Requirements: 4.2, 4.3, 4.4_

- [ ] 7. E2E テストによる検証
- [x] 7.1 E2E テストの土台を作る
  - 別のソースセットと `e2eTest` タスクを作り、Playwright for Java とブラウザ（Chromium）の取得の手順を用意する
  - アプリをランダムポートと Testcontainers の PostgreSQL で起動し、OSM のタイルの要求を差し止めて空の画像を返す
  - 一覧画面を開き、地図と OSM の出典とフッターの3つの出典が出ることを確かめる最初のテストが、ネットワークに出ずに `./gradlew e2eTest` で通る
  - _Requirements: 8.2, 8.3, 8.4_

- [x] 7.2 登録と方位の指定の流れを E2E で確かめる
  - 地図のクリックで緯度・経度が入り、ドラッグで更新され、保存すると一覧に出ることを確かめる
  - 方位の入力で矢印の角度が変わり、方位指定のモードで真南の地点をクリックすると 180 前後が入り、位置が未指定なら案内が出て方位が変わらないことを確かめる
  - 誤った値で保存したとき、マーカーと矢印が入力した位置と向きのまま残ることを確かめる
  - `./gradlew e2eTest` でこれらのテストが通る
  - _Requirements: 1.1, 1.2, 1.3, 2.9, 3.3, 3.4, 3.5_

- [x] 7.3 一覧の地図、比較対象の切り替え、削除の流れを E2E で確かめる
  - 全マーカーが表示範囲に収まり、ポップアップに名前・種別・方位・編集へのリンクが出ることを確かめる
  - 比較対象の切り替えでページが読み直されず、表示だけが変わることを確かめる
  - 削除の確認を取り消すと何も変わらず、同意すると一覧と地図から消えることを確かめる
  - `./gradlew e2eTest` でこれらのテストが通る
  - _Requirements: 4.2, 4.3, 4.5, 6.1, 6.2, 6.3_

## Implementation Notes
- 1.1: core.filemode=false のため、gradlew はコミット時に `git add --chmod=+x` で実行ビットを付ける。.gitattributes は `* text=auto eol=lf`（Spotless が Windows で CRLF を期待しないように）
- 1.1: 版は Spring Boot 4.1.3、Modulith 2.1.3、Testcontainers 2.0.5（モジュール名は testcontainers-postgresql）、JUnit Jupiter 6.0.3。spring-boot-testcontainers を追加済み（@ServiceConnection 用）
- 1.2: ローカルの DB は compose.yaml（postgres:17.12、127.0.0.1:5432 固定、ボリューム postgres-data）。本番の DB 接続は環境変数 DB_URL / DB_USERNAME / DB_PASSWORD（CDK のタスク定義で合わせる）
- 1.3: Testcontainers 2.0.5 は `org.testcontainers.postgresql.PostgreSQLContainer`（ジェネリクスなし）。ArchUnit の規約は allowEmptyShould(true) なので、クラスが増えるまで空で通る。モジュール間の規約は「他モジュールの型は adapter.out.<他モジュール名> だけ」で、config からの参照も違反になる（spot-comparison で注意）
- 2.2: Spring Boot 4 の `@WebMvcTest`/MockMvc は `spring-boot-starter-webmvc-test` にある（追加済み）。スクリプトのない画面はレイアウトの第3引数に `~{}` を渡す。htmx-setup.js の読み込みは 2.3 でレイアウトに足す
- 2.3: 共通の例外ハンドラは `@Order(LOWEST_PRECEDENCE)` で `Exception` を受ける。モジュールの `@ControllerAdvice`（spots の例外ハンドラなど）には、より高い優先度の `@Order` を明示しないと順位が同じになり、どちらが働くか決まらない。`ErrorResponse` を実装しない MVC の例外（MethodArgumentTypeMismatchException など）は、モジュール側で扱わないと 500 になる。404/5xx の画面は MockMvc では検証できないので、ErrorPagesTest（RANDOM_PORT + Testcontainers）で確かめる
- 3.1: Modulith 2.1.3 では、型に @NamedInterface を付けても直下のほかの型は名前なしのインターフェースとして公開されたまま残る。境界は 5.1 の ModularityTest（allowedDependencies の明示と spots::query だけへの依存）で守る。`asJavaClasses()` は型を重複して返すので distinct() する
- 3.2: 永続化アダプタは `Spot.restore(UUID id, String name, double latitude, double longitude, String spotType, int seawardBearingDeg, @Nullable String memo, boolean comparisonTarget, @Nullable String tideStationCode)` で復元する（業務ルールは再検査しない）。jMolecules の DDD 注釈は依存に入っていないので使っていない
- 3.3: テスト用のフェイク `InMemorySpotRepository`（spots.application のテストパッケージ、package-private）は入れた順を保ち、別の識別子で同じ名前を save すると DuplicateSpotNameException を投げる。`with(Spot...)` で検査なしに前提のデータを入れられる
- 3.4: ManageSpotsService はクラスに jakarta の @Transactional（final にしない）。isNameAvailable は null/空白で true、長すぎる名前でも例外にしない（フォームの 422 の再表示から呼ぶため）
- 4.1: SpotPersistenceAdapter は @Component で自分を Bean にしている。5.1 の SpotsConfig で SpotRepository の Bean を二重に定義しない。Boot 4 の @DataJpaTest は `spring-boot-starter-data-jpa-test`（追加済み）。Hibernate が一意制約の違反を WARN で記録する（アダプタ自身はログを出さない）
- 4.2: コントローラーを足すとアプリ全体の起動にユースケースの Bean が要るため、SpotsConfig（FindSpotsUseCase と ManageSpotsUseCase の Bean）を 5.1 から前倒しで作った。タスクの並びの見落とし
- 4.3: SpotWebExceptionHandler は `@Order(HIGHEST_PRECEDENCE)`、`assignableTypes = {SpotListController.class}`（4.4 で SpotFormController を足す）。削除の操作は `spots/fragments/delete-button :: delete-button(spotId, spotName)` を再利用する。core の課題: モジュールのアドバイスがないコントローラーでは MethodArgumentTypeMismatchException が共通のハンドラで 500 になる（将来 core で 400 にするか検討）
- 4.4: POST の保存成功の分岐は UnsupportedOperationException の仮置き（4.5 で SpotForm.toDraft() を使って置き換える）。緯度・経度・方位は type=text（inputmode 付き）にして不正な値も再表示する。地図の div は data-latitude-input / data-longitude-input / data-bearing-input を持つ（6.2 で使う）
- 4.5: 保存の成功は RedirectView（303、相対の Location）。保存先の障害の 503 の編集画面では、DB を読み直さないので削除ボタンを出さない。入力の誤りの経路で isNameAvailable が保存先の障害を投げると 500 になる（設計の範囲外。validate-impl で再検討）
- 5.1: ModularityTest は `ApplicationModuleInformation.of(basePackage).getDeclaredDependencies()` で宣言を読み、未宣言（OPEN_TOKEN）と spots::query 以外の spots への依存を失敗にする。UTF-8 でないフォームの値は Tomcat の InvalidParameterException が共通のハンドラで 500 になる（core の課題として記録）
- 5.2: `./gradlew architectureDocs` は generated/ を消してから作り直す（Documenter の既定）。PlantUML 1.2026.9 を専用の configuration で、smetana 配置・SANDBOX・--disable-metadata で動かす（Graphviz 不要、外部サーバーなし）。生成後に改行を LF に揃える。モジュールを足したら生成し直してコミットする
- 6.1: 地図の共通部品は core/base-map.js（createBaseMap、showJapan、JAPAN_BOUNDS、data-map-ready）。Leaflet は画面の scripts フラグメントで classic script として読み、自前の JS は ES モジュールで import する。bootRun で日本全体の地図・タイル・OSM の出典の表示をブラウザで確認済み。bootRun をサブエージェントに任せると止まりやすいので、親が時間を区切って行う
- 6.2: フォームの地図は spots/spot-form-map.js の initSpotFormMap。状態は地図の要素の data-has-marker / data-arrow-deg / data-picking と、案内の hidden 属性で E2E から読める。方位指定のボタンは JS が動くまで hidden。ブラウザでクリック・ドラッグ・矢印・方位の指定・422 の再表示を確認済み
- 6.3: 一覧の地図は spots/spot-list-map.js の initSpotListMap。マーカーの数は data-marker-count、マーカーの title/alt は名前。ブラウザで全体表示・ポップアップ・script を含む名前のエスケープを確認済み
- 7.1: E2E は E2ETestBase を継承する（RANDOM_PORT + Testcontainers、クラスごとのブラウザ、テストごとのコンテキスト、localhost 以外の要求は OSM タイルだけスタブで返し他は中止して記録、テストの前に spot を空にする）。Playwright 1.65.2。初回の playwrightInstall は約 745MB・6 分（CI ではキャッシュする）。e2e のソースのコンパイルは check に含めた
- 7.3: 4.2 の E2E は「全マーカーが地図の枠内」までを確かめ、ぴったり収める（日本全体の表示との区別）までは見ない。本番コードを一時的に壊す確認は環境の権限で拒否された
