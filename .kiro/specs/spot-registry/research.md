# 調査と設計判断の記録

---
**目的**: spot-registry の技術設計の根拠となる調査結果、比較した案、判断の理由を残す。

**使い方**: design.md には結論だけを書き、比較や調査の詳細はここに置く。
---

## 概要
- **機能**: `spot-registry`
- **調査の範囲**: 新規機能（コードのない状態から作る）。アプリ全体の共通基盤（`core`）を含むため、フル調査を行った
- **主な発見**:
  - Spring Boot 4.2.0 は 2026-11 に GA になったと報じられているが、Spring Modulith 2.2 は RC1（2026-10）までしか確認できない。Modulith 2.1（GA、Boot 4.1 向け）と組み合わせる Spring Boot 4.1.x を採用する
  - htmx 4 は開発中、Leaflet 2.0 は beta のまま。安定版の htmx 2.0.x と Leaflet 1.9.4 を使う
  - 地図まわりの要件（クリック・ドラッグ・方位の矢印・地図による方位指定・全マーカーが収まる表示）はブラウザ側でしか検証できない。Playwright for Java による少数の E2E テストを別タスクとして設ける

## 調査の記録

### Spring Boot と Spring Modulith の版の組み合わせ
- **きっかけ**: tech.md は「Spring Boot 4.x」としか決めていない。Modulith の対応版に合わせる必要がある
- **参照した情報**:
  - [Spring Boot 4.1.0 available now](https://spring.io/blog/2026/06/10/spring-boot-4/)、[Spring Boot 4.1.2 available now](https://spring.io/blog/2026/10/23/spring-boot-4-1-2-available-now/)
  - [Spring Boot 4.2.0-RC1 available now](https://spring.io/blog/2026/10/23/spring-boot-4-2-0-RC1-available-now/)、[endoflife.ai: Spring Boot 4.2](https://endoflife.ai/spring-boot/4.2)
  - [Spring Modulith 2.1 GA](https://spring.io/blog/2026/06/11/spring-modulith-2-1-ga-2-0-7-and-1-4-12-released/)、[Spring Modulith 2.2 RC1](https://spring.io/blog/2026/10/23/spring-modulith-2-2-rc1-2-1-2-2-0-9-and-1-4-14-released/)
- **わかったこと**:
  - Spring Boot 4.1 は 2026-06 に GA。最新のパッチは 4.1.2（2026-10-23）
  - Spring Boot 4.2.0 は 2026-11-19 に GA と第三者の情報にあるが、公式の告知は RC1 までしか確認できなかった
  - Spring Modulith 2.1 は Boot 4.1 に合わせて GA。2.2 は RC1 まで確認した
  - Modulith 2.0 から jMolecules 2025.0 系に上がっている
- **設計への影響**: Spring Boot 4.1.x と Spring Modulith 2.1.x を採用する。Modulith 2.2 の GA を確認したら、Boot 4.2 と一緒に上げる（リスクに記載）

### 画面まわりのライブラリ（htmx、Leaflet）
- **きっかけ**: tech.md は htmx と Leaflet を採用するとしているが、版は決めていない
- **参照した情報**: [htmx quirks（responseHandling の例）](https://htmx.org/quirks/)、[htmx 4 の移行ガイド](https://four.htmx.org/migration-guide-htmx-4/)、[Leaflet 2.0 alpha の告知](https://leafletjs.com/2025/05/18/leaflet-2.0.0-alpha.html)、[Leaflet 2.0 への移行ガイド](https://unpkg.com/leaflet@2.0.0-beta.5/MIGRATION.md)
- **わかったこと**:
  - htmx 2 は `htmx.config.responseHandling` で、ステータスごとに差し替えるかどうかを決められる。422 などを差し替える設定例が公式にある
  - htmx 4 では `responseHandling` が廃止され、`hx-status` などに置き換わる。まだ開発中
  - Leaflet 2.0 は beta が続いている（グローバルの `L` の廃止、ES モジュール化）。安定版は 1.9.4
- **設計への影響**:
  - htmx 2.0.x を使い、`responseHandling` の設定は `core` の1つのスクリプトにまとめる。htmx 4 へ移るときは、そのファイルだけを書き換えればよい
  - Leaflet 1.9.4 を使い、地図の生成は `core` の `base-map.js` にまとめる。Leaflet 2.0 へ移るときの影響をここに閉じる

### 画面ライブラリの配り方
- **きっかけ**: CDN から読み込むか、アプリから配るかを決める
- **わかったこと**: WebJars（`org.webjars.npm:*`）を使うと、Gradle で版を固定でき、アプリと同じオリジンから配れる。`webjars-locator-lite` を入れると、パスに版を書かずに済む
- **設計への影響**: htmx と Leaflet は WebJars で取り込む。テストでも外部の CDN に出ない。CloudFront では `/webjars/**` も静的ファイルとしてキャッシュしてよい（deployment への申し送り）

### ヘキサゴナルの検査（jMolecules + ArchUnit）
- **きっかけ**: architecture.md は、規約を検査するテストを spot-registry で最初に用意するとしている
- **参照した情報**: [jmolecules-archunit](https://central.sonatype.com/artifact/org.jmolecules.integrations/jmolecules-archunit)、[jMolecules Hexagonal Architecture](https://learning-jmolecules.pages.dev/jmolecules-hexagonal)
- **わかったこと**:
  - jMolecules は `org.jmolecules.architecture.hexagonal` に `@PrimaryPort`、`@SecondaryPort`、`@PrimaryAdapter`、`@SecondaryAdapter` などの注釈を持つ
  - 検査は `jmolecules-archunit` の `JMoleculesArchitectureRules` で行う
- **設計への影響**: 入力 port と出力 port は型に注釈を付け、アダプタはパッケージ（`package-info.java`）に注釈を付ける。`ensureHexagonal()` の正確な名前と挙動は実装時に確かめる（下の「実装時に確かめること」）

### 地図の操作と OSM タイルの利用条件
- **きっかけ**: 要件 1.1〜1.2、3.3〜3.5、4.2〜4.4、8.3〜8.4
- **わかったこと**:
  - Leaflet の標準の `TileLayer` は、表示範囲に必要なタイルだけを読み込む。先読みのプラグインを使わなければ、OSM の利用条件（一括の先読みとオフライン保存の禁止）を守れる
  - Web メルカトルは角度を保つので、地図上の矢印を方位の角度だけ回転させれば、その地点での真方位と一致する。矢印は回転させた `DivIcon` で描く
  - 2点間の方位は大圏の初期方位の式で求め、整数に丸めて 0〜359 に収める
  - Leaflet のポップアップに文字列の HTML を渡すと、利用者が入力した名前でスクリプトを差し込まれるおそれがある。ポップアップの中身は DOM の要素と `textContent` で作る
- **設計への影響**: 方位の計算はブラウザ側の小さな純粋関数（`geo.js`）にする。E2E テストではタイルの要求を Playwright で差し止め、空の画像を返す（テストからネットワークに出ない）

### 名前の並び順
- **きっかけ**: 要件 4.1、7.2 の「名前順」
- **わかったこと**: PostgreSQL の `ORDER BY` は DB の照合順序に左右される。ローカル（Docker）、テスト（Testcontainers）、RDS で照合順序が同じとは限らない
- **設計への影響**: 並び順はドメインの比較関数（`java.text.Collator` の日本語ロケール。同じ順位なら識別子で決める）で決め、DB の照合順序に頼らない。件数は数十件の想定なので、全件を読んでから並べても問題ない

## アーキテクチャの方式の比較

| 案 | 内容 | 長所 | 短所・制約 | 備考 |
|---|---|---|---|---|
| ヘキサゴナル（採用） | ports & adapters。中心は素の Java | 基幹システムの予行練習という目的に合う。アダプタを差し替えやすい | CRUD に対して変換の手間が多い | steering（architecture.md）の方針 |
| レイヤード（Controller → Service → Repository） | Spring の一般的な形 | 書く量が少ない | ドメインが JPA に依存しやすい | steering と合わないので不採用 |

## 設計判断

### 判断: Spring Boot 4.1.x + Spring Modulith 2.1.x を使う
- **背景**: Boot 4.2 は GA と報じられているが、Modulith の対応版（2.2）の GA を確認できない
- **比較した案**:
  1. Boot 4.2.0 + Modulith 2.2 — 最新だが、Modulith 2.2 の GA が未確認
  2. Boot 4.1.x + Modulith 2.1.x — どちらも GA を確認できた
- **採用した案**: 2
- **理由**: 規約の検査（Modulith の `verify()`）は土台なので、確実に動く組み合わせを優先する
- **トレードオフ**: 4.2 の新機能（実行可能 jar の起動の高速化など）は後回しになる
- **今後の対応**: Modulith 2.2 の GA を確認したら、Boot 4.2 と一緒に上げる

### 判断: `core` を Spring Modulith の「開いたモジュール」にする
- **背景**: `core` には `Coordinates`、`BusinessException`、`NavigationItem` などの共通の値と、画面の部品をサブパッケージ（`core.web` など）に分けて置く。Modulith の既定では、サブパッケージは他のモジュールから見えない
- **比較した案**:
  1. 全部を `core` の直下に置く — パッケージが平らになり、Web の部品と素の値が混ざる
  2. 名前付きインターフェース（`@NamedInterface`）で公開する範囲を決める — 宣言が増える
  3. `@ApplicationModule(type = Type.OPEN)` で `core` 全体を公開する
- **採用した案**: 3
- **理由**: `core` は機能モジュールに依存しない共有の土台で、隠す内部がほとんどない。機能モジュール（`spots` など）は閉じたままにする
- **トレードオフ**: `core` の内部の型にも依存できてしまう。`core` を Web やドメインの便利置き場にしないよう、レビューで確かめる

### 判断: 識別子は UUID をアプリ側で振る
- **背景**: 釣り場の識別子は他のモジュールに渡り、spot-comparison の画面の URL にも出る
- **比較した案**:
  1. DB の連番（identity） — 保存するまでドメインのオブジェクトに識別子がない
  2. UUID をアプリで振る
- **採用した案**: 2（`SpotId.generate()`、`UUID.randomUUID()`）
- **理由**: 保存の前後でドメインのオブジェクトの形が変わらない。将来モジュールを別サービスに切り出すときも、DB の連番に依存しない
- **トレードオフ**: URL が長くなる。少人数の利用なので問題にならない

### 判断: 入力の検証は Web の入力アダプタで行い、上限などの値は公開 API の定数を共有する
- **背景**: error-handling.md は、入力の誤りを Bean Validation で扱い、ドメインの不変条件の違反を想定外の失敗とするとしている。上限（名前 50 文字など）をフォームとドメインの2か所に書くと、片方だけ直す事故が起きる
- **採用した案**: 公開 API に `SpotConstraints`（定数だけのクラス）を置き、フォームの注釈とドメインの値オブジェクトの両方がそれを参照する。名前の重複（2.2）は業務ルールなのでユースケースで判定する
- **理由**: 入力アダプタはドメインのサブパッケージに依存できない（architecture.md）。公開 API の定数なら、どちらからも参照できる
- **補足**: 要件 2.9（エラーのある項目をすべて示す）のため、入力の誤りがあるときも、入力アダプタは `ManageSpotsUseCase.isNameAvailable` を呼び、重複していれば名前欄のエラーに加える。判定そのものはユースケースが行う

### 判断: 文字数は Unicode のコードポイントで数える
- **背景**: 要件の「50文字」「1000文字」。Java の `String.length()` は UTF-16 の単位で数えるので、絵文字が2文字になる。PostgreSQL の `varchar(n)` は文字（コードポイント）で数える
- **採用した案**: コードポイントで数える独自の制約注釈（`@MaxCodePoints`）を使う
- **理由**: 画面の検証と DB の上限を一致させる

### 判断: 保存の失敗（1.8）はフォームを再表示する
- **背景**: error-handling.md では、DB の障害は「想定外の失敗」として共通のハンドラで 500 にする。しかし要件 1.8 は、入力した値を保ったままフォームを再表示することを求めている
- **採用した案**: 永続化アダプタが `DataAccessException`（一意制約の違反を除く）を捕まえ、公開 API の `SpotStorageException`（非検査例外。`BusinessException` ではない）に変えて投げる。フォームのコントローラーだけがこれを捕まえ、ステータス 503 でフォームを再表示する。ERROR のログはそのコントローラーで1回だけ出す
- **理由**: 入力アダプタに永続化の技術（Spring Data の例外）を知らせずに、要件を満たせる
- **トレードオフ**: error-handling.md の「想定外の失敗は共通のハンドラ」からの例外になる。対象は釣り場の保存フォームだけとし、design.md に明記する

### 判断: 一意制約の違反は永続化アダプタの中で業務例外に変える
- **背景**: 重複の確認と保存の間に別の利用者が同じ名前で保存すると、DB の一意制約に違反する。JPA は通常コミットのときに SQL を流すので、例外がアダプタの外（トランザクションの境界）で起きてしまう
- **採用した案**: 永続化アダプタは `saveAndFlush` で SQL をすぐに流し、`DataIntegrityViolationException` を捕まえて `DuplicateSpotNameException` に変える
- **理由**: 技術の例外をアダプタの中で出力 port の約束に変える（error-handling.md の層ごとの扱い）

### 判断: 状態をサーバーのセッションに持たない
- **背景**: 削除のあとの「削除しました」「見つかりませんでした」の表示（6.2、6.4）に、Spring のフラッシュ属性を使うと HTTP セッションに依存する。ECS のローリング更新では新旧のタスクが同時に動くので、アプリはステートレスにする（tech.md）
- **採用した案**: 一覧の URL に告知の種類を付ける（`/spots?notice=deleted`）。告知の種類は列挙（`SpotNotice`）で受け取り、文言はメッセージファイルから引く。利用者の入力を画面にそのまま出すことはない
- **理由**: セッションなしで PRG と htmx の `HX-Redirect` の両方に使える

### 判断: 同時に編集したときは後勝ちにする
- **背景**: 要件は、同時に編集したときの競合の検出を求めていない（5.4 で、削除済みの釣り場の扱いだけを決めている）
- **採用した案**: 楽観ロック（版の列）は入れず、後から保存した内容で上書きする
- **理由**: 要件にない画面と処理を増やさない（設計の単純化）
- **今後の対応**: 仲間の間で上書きが問題になったら、要件を追加して版の列を足す（列の追加は後方互換のマイグレーションでできる）

### 判断: 画面の骨格は Thymeleaf の標準のフラグメントで作る
- **比較した案**: Thymeleaf Layout Dialect（追加の依存） / 標準のフラグメントに引数を渡す方式
- **採用した案**: 標準のフラグメント（`layout(title, content, scripts)`）
- **理由**: 依存を増やさずに、後続の機能が同じ骨格を使える（8.10）

### 判断: ナビゲーションは各モジュールが Bean で登録する
- **背景**: `core` は機能モジュールに依存できない（architecture.md）が、共通ヘッダーには主要な画面へのリンクが必要（8.1）
- **採用した案**: `core` は `NavigationItem`（表示名、パス、並び順）を集める `NavigationRegistry` を持ち、各モジュールは自分の `config` で `NavigationItem` の Bean を登録する。レイアウトは `${@navigationRegistry.items()}` で参照する
- **理由**: 後続の機能を足すときに `core` を変更しなくて済む（architecture.md の「組み立てとライフサイクル」）。Bean の参照にすると、Spring Boot のエラー画面（`BasicErrorController`）でもナビゲーションを出せる

### 判断: 地図の操作の検証に Playwright for Java を使う
- **背景**: tech.md には、ブラウザで動く JavaScript を検証する手段が決まっていない。地図の要件（1.1、1.2、3.3〜3.5、4.2〜4.4、6.1〜6.3）はブラウザでしか確かめられない
- **比較した案**:
  1. 手動で確認する — 退行に気づけない
  2. JavaScript の単体テストの環境（Node.js と Vitest など）を足す — Java だけで完結させる方針（ADR-0003）に反する
  3. Playwright for Java で、少数の E2E テストを書く
- **採用した案**: 3。`src/e2eTest/java` の別のソースセットと `./gradlew e2eTest` タスクにし、通常の `./gradlew test` とは分ける
- **トレードオフ**: CI でブラウザのダウンロードが必要になり、時間がかかる
- **今後の対応**: 判断は ADR-0017（ステータス: 採用（実装前））に残し、tech.md の「テスト」と deployment.md の「CI/CD の流れ」に同期した。CI ではプルリクエストのたびに実行する（設計レビューの指摘3を受けて追記）

### 判断: 他のモジュールに渡す型を名前付きインターフェース `spots::query` に絞る（設計レビューの指摘1）
- **背景**: モジュールの直下はすべて公開 API になるので、書き込みの入力 port（`ManageSpotsUseCase`）も後続のモジュールから呼べてしまう。「他機能には読み取りだけを渡す」（要件 7）という境界を、レビューではなく検査で守りたい
- **比較した案**:
  1. 書き込みの入力 port を `application` に移す — steering（入力 port は直下に置く）と合わない
  2. ArchUnit で、他のモジュールから使ってよい型を列挙する — Modulith の宣言と二重になる
  3. Spring Modulith の名前付きインターフェース（`@NamedInterface("query")`）を読み取りの型に付け、後続のモジュールは `allowedDependencies = {"core", "spots::query"}` と宣言する
- **採用した案**: 3。対象は `FindSpotsUseCase`、`SpotView`、`SpotId`、`SpotType`
- **理由**: 入力 port の置き場所の規約を変えずに、Modulith の `verify()` だけで境界の違反を検出できる
- **今後の対応**: 型に名前付きインターフェースを付けたとき、直下のほかの型がどう扱われるか（暗黙の公開が残るか）を実装時に確かめる。後続のモジュールが `spots::query` 以外に依存すると `verify()` が失敗することを、`ModularityTest` で確かめる

### 判断: DB からの復元では、登録・編集の業務ルールを検査しない（設計レビューの指摘2）
- **背景**: 日本周辺の範囲や文字数の上限を、`Spot` を作るたびに検査すると、後でルールを狭めたときに保存済みの行が読めなくなり、一覧画面が全員に対して失敗する。後方互換で進める方針（ADR-0016）とも合わない
- **採用した案**: 登録・編集（`Spot.register`、`revise`）では業務ルールを検査し、永続化アダプタからの復元（`Spot.restore`）では構造上の制約（DB の制約と同じ範囲）だけを検査する
- **理由**: 業務ルールは「新しく受け付ける値」への約束であり、保存済みのデータの読み出しを止める理由にしない
- **トレードオフ**: 今のルールに合わない釣り場が一覧に残りうる。次に編集したときに新しいルールで検査される

### 判断: 前後の空白は `String.strip()` で除く（設計レビューでの補足）
- **背景**: 日本語の入力では、名前の前後に全角スペース（U+3000）が入りやすい。`String.trim()` は U+0020 以下の文字しか除かない
- **採用した案**: フォームの `@InitBinder` とドメインの `SpotName`・`TideStationCode` の両方で `String.strip()`（`Character.isWhitespace` の空白）を使う
- **理由**: 入力アダプタとドメインで空白の定義がずれると、名前の重複の判定（2.2）がずれる

### 判断: フォーマッタは Spotless + palantir-java-format にする
- **背景**: tech.md は「Spotless のルールは spot-registry の design で決める」としている
- **比較した案**: google-java-format（インデント 2、100 桁） / palantir-java-format（インデント 4、120 桁。Spring のコードに近い見た目）
- **採用した案**: palantir-java-format。あわせて、使っていない import の削除、行末の空白の削除、ファイル末尾の改行を行う。ワイルドカード import は禁止する（structure.md）
- **理由**: ラムダやメソッドチェーンの多い Spring のコードで読みやすい

### 判断: モジュール構成の図を Documenter でコードから生成する（設計の承認後に追加）
- **背景**: 基幹システムの規模では手書きの図がすぐ破綻するため、「アーキテクチャをコードとして管理する」型を本番の前に試す（2026-12-13 のユーザーの方針）
- **採用した案**: Spring Modulith の `Documenter` で図と Canvas を `docs/architecture/generated/` に生成してコミットし、PlantUML で SVG に変換する。CI で生成し直して差分がないことを確かめる
- **理由と比較**: ADR-0018 を正本とする
- **確かめること**: Spring Modulith 2.1 の `Documenter` は PlantUML（C4 が既定）で出力する（context7 で確認）。出力先の変更方法と、Graphviz なしで SVG に変換できるかは実装時に確かめる

## 設計の統合（design-synthesis）

### 一般化
- 「一覧」「比較対象だけの一覧」「識別子で1件」（7.1〜7.3）は、同じ `SpotView` を返す読み取りの入力 port（`FindSpotsUseCase`）にまとめた
- 登録と編集（1.3、5.2）は同じ入力 `SpotDraft` と同じ検証を使う。フォームのテンプレートも1つにする
- 地図の生成（タイル、出典表示、日本全体の表示）は、後続の機能も使う `core` の `base-map.js` にまとめた

### 作るか、既存のものを使うか
- 方位の計算: ライブラリ（Turf.js など）は使わず、大圏の初期方位の式を十数行で書く。依存を増やすほどの量ではない
- 画面の骨格: Layout Dialect を使わず、Thymeleaf の標準機能で足りる
- ローカルの DB: Spring Boot の Docker Compose 対応（`spring-boot-docker-compose`）を使い、`./gradlew bootRun` で PostgreSQL も起動する（8.5 の「サーバーを起動するだけ」）
- 要求 ID: Spring Boot のトレース機能は入れず、小さなフィルタで MDC に入れる（error-handling.md の方針どおり）

### 単純化
- 書き込みのユースケースは、登録・編集・比較対象の切り替え・削除を1つの入力 port（`ManageSpotsUseCase`）にまとめた
- 作成日時・更新日時の列は、要件にないので持たない
- 楽観ロックは入れない（上の判断）
- CSP などのセキュリティヘッダーは入れない（要件になく、Leaflet のインラインスタイルとの調整が必要になる）。必要になったら `core` に追加する

## リスクと対策
- Spring Boot 4 系の新しいスターター名（モジュール化された `spring-boot-starter-webmvc`、`spring-boot-starter-flyway` など）や Jackson 3 の扱いに、実装時に戸惑う — 実装の最初のタスクで、空のアプリが起動しテストが通ることを確かめる
- `ensureHexagonal()` などの jMolecules の API 名が、調べた資料と違う — 最初の検査のテストで確かめ、違っていれば design の該当箇所を直す
- E2E テストがタイルの読み込みや非同期の描画で不安定になる — タイルを差し止め、地図の状態は DOM の属性（`data-*`）で確かめる
- `core` を開いたモジュールにしたことで、何でも `core` に置かれる — `core` に置いてよいもの（素の値、画面の骨格、横断的なフィルタとハンドラ）を design に明記した

## 実装時に確かめること
- jMolecules の注釈と `JMoleculesArchitectureRules.ensureHexagonal()` の正確な API
- Spring Boot 4.1 で、Bean Validation のメッセージが `MessageSource`（`i18n/*.properties`）から引かれること
- htmx 2.0.x の最新のパッチの版と、`responseHandling` の既定値
- `webjars-locator-lite` での、版なしのパス（`/webjars/leaflet/dist/leaflet.js`）
- 直下の型に `@NamedInterface("query")` を付けたときの Spring Modulith の扱い（名前付きでない直下の型が他のモジュールから見えなくなるか）

## 参照
- [Spring Boot 4.1.0 available now](https://spring.io/blog/2026/06/10/spring-boot-4/) — 採用する版
- [Spring Modulith 2.1 GA](https://spring.io/blog/2026/06/11/spring-modulith-2-1-ga-2-0-7-and-1-4-12-released/) — 採用する版
- [htmx quirks](https://htmx.org/quirks/) — `responseHandling` の設定例
- [Leaflet 2.0 への移行ガイド](https://unpkg.com/leaflet@2.0.0-beta.5/MIGRATION.md) — 2.0 に移るときの影響
- [jmolecules-archunit](https://central.sonatype.com/artifact/org.jmolecules.integrations/jmolecules-archunit) — ヘキサゴナルの検査
- ADR-0017（地図の操作を Playwright for Java の E2E テストで検証する。採用（実装前））
- ADR-0003（Java + Spring Boot）、ADR-0004（機能モジュールとヘキサゴナル）、ADR-0005（3領域と一方向の依存）、ADR-0008（外部の障害を値で返す）、ADR-0015（認証なし）、ADR-0016（後方互換のマイグレーション）
