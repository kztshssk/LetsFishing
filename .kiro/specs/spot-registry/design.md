# 技術設計書: spot-registry

## 概要

**目的**: 釣り場レジストリは、自分と少人数の釣り仲間に、1〜3日先の釣行先を比較する起点となる「候補釣り場」の一覧を提供する。釣り場はサーバーに保存し、同じサーバーを見る全員が同じ一覧を共有する。

**利用者**: 利用者は PC のブラウザで、地図をクリックして釣り場を登録し、海側の方位を地図で指定し、一覧と地図で候補を確かめる。後続の機能（marine-conditions、spot-comparison）の開発者は、公開 API の入力 port から釣り場の一覧と属性を読み取る。

**影響**: コードのない状態から、アプリの骨格（Gradle、Spring Boot、DB の初期化、共通レイアウト、出典表示、エラーの扱い、規約の検査）を作る。後続の機能はこの骨格の上に、自分のモジュールを足すだけで画面を追加できる。

### 目標
- 釣り場の登録・編集・削除・一覧・地図表示を、要件 1〜6 のとおりに提供する
- 他のモジュールに、保存方法に依存しない読み取りの入力 port（`FindSpotsUseCase`）を提供する（要件 7）
- すべての画面で使う共通レイアウト、出典表示、エラーの見せ方、DB の初期化、規約の検査を用意する（要件 8 と steering）

### 対象外
- 釣り場の自動列挙、写真、釣果の記録、利用者ごとの権限と認証
- 気象・潮汐データの取得、潮位観測地点コードの実在の確認、最寄りの観測地点の選択（marine-conditions が担当）
- スコアの算出と比較の表示（spot-comparison が担当）
- AWS のインフラ（CDK）と CI/CD のワークフロー。アプリ側の設定（ヘルスチェック、終了処理、相対リダイレクト、構造化ログ）だけをこの spec で用意する
- 同時に編集したときの競合の検出（後勝ちにする）

## 境界の約束

### この spec が持つもの
- **`spots` モジュール**: 釣り場の集約、その永続化（`spot` テーブル）、登録・編集・削除・一覧・地図の画面
- **公開 API**: `FindSpotsUseCase`、`ManageSpotsUseCase`、受け渡し用の `SpotView`、`SpotDraft`、`SpotId`、`SpotType`、`SpotConstraints`、業務例外（`SpotNotFoundException`、`DuplicateSpotNameException`）、`SpotStorageException`
  - このうち他のモジュールに渡すのは、名前付きインターフェース `spots::query`（`FindSpotsUseCase`、`SpotView`、`SpotId`、`SpotType`）だけ。書き込みの入力 port とその入力・例外は、`spots` の中の入力アダプタだけが使う
- **`core` モジュール（共有の土台）**: 起動クラス、共通レイアウトとフッター（出典表示）、ナビゲーションの登録口、`/` のリダイレクト、404 と 5xx の画面、想定外の例外の共通ハンドラ、要求 ID のフィルタ、htmx の共通設定、地図の共通部品（`base-map.js`）、共有の値（`Coordinates`、`BusinessException`、`AppTime`）、`Clock` の Bean
- **プロジェクトの土台**: Gradle の構成、Spotless のルール、Flyway の初期化、ローカルの PostgreSQL（Docker Compose）、Spring のプロファイル（`local`、`prod`）、規約の検査のテスト（Spring Modulith、ArchUnit）、Testcontainers の共通設定、E2E テストのタスク

### 対象外
- 外部 API の取得とキャッシュ、観測地点コードの実在の確認（marine-conditions）
- 比較対象の釣り場をどう並べ、どう採点するか（spot-comparison）。`spots` は比較対象フラグを保存して返すだけ
- `core` に機能固有の画面やロジックを置くこと。`core` に置いてよいのは、素の共有の値、画面の骨格、横断的なフィルタとハンドラ、地図の共通部品だけ
- インフラのコードと CI/CD のワークフロー（別の作業で扱う）

### 許可する依存
- `spots` → `core`（`@ApplicationModule(allowedDependencies = "core")`）
- `core` → なし（機能モジュールに依存しない）
- 後続のモジュール → `spots::query` だけ（例: spot-comparison の `package-info.java` は `allowedDependencies = {"core", "spots::query"}`）。`ManageSpotsUseCase` などへの依存は Spring Modulith の `verify()` で違反になる
  - ただし Spring Modulith 2.1 では、名前付きでない直下の型（`ManageSpotsUseCase` など）は「名前なしのインターフェース」として公開されたまま残る（タスク 3.1 で確認）。`allowedDependencies` を宣言しないモジュールや `"spots"` と宣言したモジュールからは、書き込み側にも依存できてしまう
  - そのため `ModularityTest` で、`core` 以外のすべてのモジュールが `allowedDependencies` を明示していること、`spots` への依存を宣言するなら `spots::query` だけであることを確かめる
- `spots` の `domain` と `application` → 公開 API、`core` の素の値、JDK、SLF4J、JSpecify、`jakarta.transaction.Transactional`、jMolecules の注釈
- `spots` のアダプタ → Spring、JPA、Thymeleaf、Jackson
- ブラウザ → 同じオリジンの WebJars（htmx、Leaflet）と、OSM のタイルサーバー（`tile.openstreetmap.org`）

### 再検証が必要になる変更
- `SpotView`、`SpotType` の識別子（`breakwater` など）、`SpotId` の形、並び順（名前順）、観測地点コードの「なし」の表し方（`null`）を変えるとき — marine-conditions と spot-comparison
- `FindSpotsUseCase` のメソッドや、名前付きインターフェース `spots::query` に含める型を変えるとき — spot-comparison の出力アダプタと `allowedDependencies`
- 共通レイアウトのフラグメントの引数、`NavigationItem`、htmx の共通設定、エラーの部分 HTML の形を変えるとき — 画面を持つすべての後続の機能
- `core` の共有の値（`Coordinates`、`BusinessException`、`AppTime`）を変えるとき — すべてのモジュール
- 規約の検査のテスト（Modulith、ArchUnit のルール）を変えるとき — すべてのモジュール
- アーキテクチャの図の生成（`./gradlew architectureDocs`、出力先 `docs/architecture/generated/`）を変えるとき — すべてのモジュールと deployment（CI の差分の確認。ADR-0018）
- 静的ファイルのパス（`/css`、`/js`、`/webjars`）を変えるとき — deployment（CloudFront のキャッシュの対象）
- E2E テストのタスク（`./gradlew e2eTest`）の名前や前提（ブラウザ、Docker）を変えるとき — deployment（CI のプルリクエストの手順。ADR-0017）

## アーキテクチャ

### アーキテクチャの方式と境界

```mermaid
graph TB
    Browser[Browser htmx Leaflet]
    OSM[OSM tile server]

    subgraph core
        Layout[Common layout and footer]
        Nav[NavigationRegistry]
        Errors[GlobalExceptionHandler and error pages]
        ReqId[RequestIdFilter]
        BaseMap[base-map js]
    end

    subgraph spots
        subgraph adapter_in_web
            ListCtl[SpotListController]
            FormCtl[SpotFormController]
        end
        subgraph public_api
            FindUC[FindSpotsUseCase]
            ManageUC[ManageSpotsUseCase]
        end
        subgraph application
            FindSvc[FindSpotsService]
            ManageSvc[ManageSpotsService]
            Repo[SpotRepository port]
        end
        Domain[domain Spot and value objects]
        subgraph adapter_out_persistence
            PersistAd[SpotPersistenceAdapter]
        end
    end

    DB[(PostgreSQL spot table)]
    Downstream[marine-conditions and spot-comparison]

    Browser --> ListCtl
    Browser --> FormCtl
    Browser --> OSM
    ListCtl --> FindUC
    ListCtl --> ManageUC
    FormCtl --> ManageUC
    FormCtl --> FindUC
    FindSvc -.-> FindUC
    ManageSvc -.-> ManageUC
    FindSvc --> Domain
    ManageSvc --> Domain
    FindSvc --> Repo
    ManageSvc --> Repo
    PersistAd -.-> Repo
    PersistAd --> DB
    Downstream --> FindUC
    ListCtl --> Layout
    FormCtl --> Layout
    Layout --> Nav
```

- **方式**: 機能モジュール × ヘキサゴナル（steering の architecture.md のとおり）。点線は「実装する」
- **境界**: 他のモジュールから使えるのは `spots` の直下（公開 API）のうち、名前付きインターフェース `spots::query` に含めた読み取りの型だけ。`core` は開いたモジュール（`@ApplicationModule(type = Type.OPEN)`）にし、サブパッケージ（`core.web` など）も参照できるようにする
- **依存の向き**（左にあるものだけに依存してよい）:
  `core の値` → `spots の公開 API` → `domain` → `application` → `adapter`（in / out） → `config`
- **steering との整合**: ドメインとユースケースは素の Java。ユースケースの実装は `config` で `@Bean` として生成する。JPA のエンティティは永続化アダプタの外に出さない

### 技術スタック

| 層 | 採用するもの / 版 | この機能での役割 | 備考 |
|---|---|---|---|
| 画面 | Thymeleaf（Spring Boot 管理）、htmx 2.0.x、Leaflet 1.9.4 | ページと部分 HTML、比較対象フラグの切り替えと削除、地図の操作 | htmx と Leaflet は WebJars で配る（`webjars-locator-lite`） |
| サーバー | Java 25、Spring Boot 4.1.x（Spring MVC）、Spring Modulith 2.1.x | 画面、ユースケース、モジュールの境界 | Boot 4.2 は Modulith 2.2 の GA を待って上げる |
| 検証 | Bean Validation（Hibernate Validator） | フォームの入力の検証 | 文言は `i18n/*.properties` |
| データ | PostgreSQL 17、Spring Data JPA、Flyway | `spot` テーブル、マイグレーション | `ddl-auto=validate`、`open-in-view=false` |
| 規約の検査 | Spring Modulith（test）、ArchUnit、jMolecules（hexagonal、archunit） | モジュールの依存とヘキサゴナルの向きの検査 | |
| テスト | JUnit 5、AssertJ、Testcontainers 2.x（PostgreSQL）、Playwright for Java | 単体、永続化、Web、E2E | E2E は `./gradlew e2eTest` で別に実行する |
| ビルド | Gradle 9（Kotlin DSL、Wrapper）、Spotless（palantir-java-format） | ビルドとフォーマット | |
| アーキテクチャの図 | Spring Modulith の `Documenter`、PlantUML（SVG への変換） | モジュール間の依存の図と Canvas をコードから生成する | `./gradlew architectureDocs`。ADR-0018 |
| 実行環境 | Spring Boot Actuator、Docker Compose（ローカル） | ヘルスチェック、ローカルの PostgreSQL の起動 | |

版の選定の理由は `research.md` を参照する。

## ファイル構成の計画

ベースパッケージは `com.letsfishing` とする。Java のパスは `src/main/java/com/letsfishing/` からの相対で示す。

### ディレクトリ構成

```
（リポジトリのルート）
├── settings.gradle.kts            # プロジェクト名
├── build.gradle.kts               # 依存、Java 25 の toolchain、Spotless、e2eTest のソースセットとタスク
├── gradle/wrapper/                # Gradle Wrapper
├── gradlew, gradlew.bat
├── .gitattributes                 # gradlew は LF、*.bat は CRLF に固定する
├── compose.yaml                   # ローカルの PostgreSQL 17（名前付きボリュームでデータを残す）
└── docs/architecture/generated/   # Documenter の出力（.puml、.adoc）と変換した SVG。手で編集しない

src/main/java/com/letsfishing/
├── LetsFishingApplication.java    # 起動クラス（@SpringBootApplication）
├── core/
│   ├── package-info.java          # @ApplicationModule(type = OPEN)
│   ├── AppTime.java               # 時刻の基準（Asia/Tokyo の ZoneId）
│   ├── BusinessException.java     # 業務例外の基底（エラーコード付き）
│   ├── Coordinates.java           # 緯度・経度の値（地球上の範囲だけを守る）
│   ├── config/
│   │   ├── CoreConfig.java        # Clock、NavigationRegistry、RequestIdFilter の Bean
│   │   └── LetsFishingWebProperties.java # letsfishing.web.*（トップページの遷移先）
│   └── web/
│       ├── NavigationItem.java    # ヘッダーのリンク（表示名、パス、並び順）
│       ├── NavigationRegistry.java # NavigationItem の Bean を集めて並べる
│       ├── HomeController.java    # GET / → トップページの遷移先へリダイレクト
│       ├── RequestIdFilter.java   # 要求 ID を MDC と要求の属性に入れる
│       └── GlobalExceptionHandler.java # 想定外の例外 → 5xx の画面か部分 HTML、ERROR ログ
└── spots/
    ├── package-info.java          # @ApplicationModule(allowedDependencies = "core")
    ├── FindSpotsUseCase.java      # 読み取りの入力 port（@PrimaryPort、@NamedInterface("query")）
    ├── ManageSpotsUseCase.java    # 書き込みの入力 port（@PrimaryPort）
    ├── SpotView.java              # 読み取り結果の record（@NamedInterface("query")）
    ├── SpotDraft.java             # 登録・編集の入力の record
    ├── SpotId.java                # 識別子（UUID、@NamedInterface("query")）
    ├── SpotType.java              # 種別の列挙（識別子と日本語の表記、@NamedInterface("query")）
    ├── SpotConstraints.java       # 入力の上限・範囲・形式の定数
    ├── SpotNotFoundException.java # 業務例外 spots.not-found
    ├── DuplicateSpotNameException.java # 業務例外 spots.duplicate-name
    ├── SpotStorageException.java  # 保存先の障害（非検査例外、業務例外ではない）
    ├── domain/
    │   ├── Spot.java              # 集約（record）。登録・編集の業務ルール、復元、SpotView への変換
    │   ├── SpotName.java          # 前後の空白（全角を含む）を除いた名前
    │   ├── SeawardBearing.java    # 海側の方位 0〜359 の整数度
    │   ├── TideStationCode.java   # 英数字 2 文字、英大文字に揃える
    │   └── SpotOrder.java         # 名前順の比較関数（日本語の Collator、同順位は識別子）
    ├── application/
    │   ├── SpotRepository.java    # 出力 port（@SecondaryPort）
    │   ├── FindSpotsService.java  # FindSpotsUseCase の実装
    │   └── ManageSpotsService.java # ManageSpotsUseCase の実装（@Transactional）
    ├── adapter/
    │   ├── in/web/
    │   │   ├── package-info.java  # @PrimaryAdapter
    │   │   ├── SpotListController.java # 一覧、比較対象の切り替え、削除
    │   │   ├── SpotFormController.java # 新規・編集のフォームと保存
    │   │   ├── SpotForm.java      # フォームの値と Bean Validation の注釈
    │   │   ├── MaxCodePoints.java # コードポイントで数える文字数の制約注釈と検証器
    │   │   ├── SpotMapMarker.java # 地図に渡す JSON の要素（record）
    │   │   ├── SpotNotice.java    # 一覧に出す告知の種類（deleted、not-found）
    │   │   └── SpotWebExceptionHandler.java # spots の業務例外 → 404 の画面か部分 HTML
    │   └── out/persistence/
    │       ├── package-info.java  # @SecondaryAdapter
    │       ├── SpotJpaEntity.java # spot テーブルの JPA エンティティ
    │       ├── SpotJpaRepository.java # Spring Data のリポジトリ
    │       └── SpotPersistenceAdapter.java # SpotRepository の実装、例外の変換
    └── config/
        └── SpotsConfig.java       # ユースケースの Bean、NavigationItem の登録（永続化アダプタは @Component で自身が Bean になり、ここでは SpotRepository として受け取る）

src/main/resources/
├── application.yml                # 共通の設定（下の「設定」を参照）
├── application-local.yml          # ローカル: Docker Compose、人が読むログ
├── application-prod.yml           # 本番: 環境変数の DB 接続、JSON のログ
├── db/migration/V1__create_spot.sql
├── i18n/core.properties           # 共通の文言（ナビ、エラー画面、通信の失敗）
├── i18n/spots.properties          # spots の文言（検証エラー、告知、ラベル）
├── templates/
│   ├── layout.html                # 共通レイアウト layout(title, content, scripts)。ヘッダー、フッター（出典）
│   ├── fragments/error-panel.html # htmx 用のエラーの部分 HTML
│   ├── error/404.html             # 存在しない画面（共通レイアウトの中）
│   ├── error/5xx.html             # 想定外の失敗（要求 ID だけを出す）
│   └── spots/
│       ├── list.html              # 一覧と地図
│       ├── form.html              # 新規・編集の共通フォームと地図
│       ├── not-found.html         # 釣り場が見つからない
│       └── fragments/comparison-toggle.html # 比較対象フラグの部分 HTML
└── static/
    ├── css/app.css                # 共通のスタイル
    └── js/
        ├── core/htmx-setup.js     # responseHandling と通信の失敗の表示
        ├── core/base-map.js       # Leaflet の地図、OSM タイル、出典、日本全体の表示
        ├── spots/geo.js           # 方位の計算（純粋関数）
        ├── spots/spot-form-map.js # フォームの地図（位置、ドラッグ、矢印、方位の指定）
        └── spots/spot-list-map.js # 一覧の地図（マーカー、ポップアップ、全体の表示）

src/test/java/com/letsfishing/
├── ModularityTest.java            # Spring Modulith の verify()、spots::query の構成
├── ArchitectureDocumentationTest.java # Documenter で図と Canvas を生成する（architectureDocs タスクだけで実行）
├── HexagonalArchitectureTest.java # jMolecules + ArchUnit の規約
├── TestcontainersConfiguration.java # PostgreSQL 17 のコンテナ（@ServiceConnection）
├── core/web/CommonLayoutTest.java # ヘッダー、フッター、404、/ のリダイレクト、5xx
└── spots/
    ├── domain/                    # SpotNameTest、SeawardBearingTest、TideStationCodeTest、SpotTest、SpotOrderTest
    ├── application/               # FindSpotsServiceTest、ManageSpotsServiceTest、InMemorySpotRepository（フェイク）
    ├── adapter/in/web/            # SpotFormControllerTest、SpotListControllerTest（@WebMvcTest）
    └── adapter/out/persistence/   # SpotPersistenceAdapterTest（Testcontainers）

src/e2eTest/java/com/letsfishing/spots/
└── SpotRegistryE2ETest.java       # Playwright for Java。地図の操作と一覧の動き
```

### 変更するファイル
- `.gitignore` — Gradle の出力（`build/`、`.gradle/`）と Playwright の出力を無視する（既にあれば変更しない）

### 実装で追加したファイル（実装後に同期）
上の計画に加えて、実装の中で次を足した。どれも計画の責務の範囲内で、境界は変えていない。
- **テンプレート**: `templates/spots/fragments/delete-button.html`（一覧と編集画面で共有する削除の操作）、`templates/error/4xx.html`（404 以外の要求の誤り）
- **テスト（src/test）**: `LetsFishingApplicationTests`、`core/web/ErrorPagesTest`（実サーバーでのエラー画面。MockMvc ではエラーの転送を再現できない）、`core/web/RequestIdFilterTest`、core の値と設定の単体テスト、`spots/` の公開 API の単体テスト、`spots/SpotsApplicationIntegrationTest`（アプリ全体の起動）、`SpotPersistenceAdapterFailureTest`（例外の変換）、`SpotPersistenceRestartTest`（再起動しても保持、8.6）
- **E2E（src/e2eTest）**: `e2e/E2ETestBase`（外部への要求の遮断とタイルのスタブ）と、流れごとに分けた `SpotRegistrationE2ETest`、`SpotListE2ETest`
- **ビルド**: `generateArchitectureDocs`・`architectureDocs`（PlantUML の専用の configuration）、`playwrightInstall`・`e2eTest`。e2e のソースのコンパイルは `check` に含める

## システムの流れ

### 登録と編集の保存

```mermaid
sequenceDiagram
    participant B as Browser
    participant C as SpotFormController
    participant M as ManageSpotsUseCase
    participant R as SpotRepository
    participant D as PostgreSQL

    B->>C: POST spots or spots id
    C->>C: Bean Validation
    alt 入力の誤りがある
        C->>M: isNameAvailable
        C-->>B: 422 フォームを入力値付きで再表示
    else 入力の誤りがない
        C->>M: register or update
        M->>R: existsByName
        alt 名前が重複
            M-->>C: DuplicateSpotNameException
            C-->>B: 422 名前欄のエラー付きで再表示
        else 重複なし
            M->>R: save
            R->>D: insert or update and flush
            alt 一意制約の違反
                R-->>M: DuplicateSpotNameException
                M-->>C: DuplicateSpotNameException
                C-->>B: 422 名前欄のエラー付きで再表示
            else DB の障害
                R-->>C: SpotStorageException
                C-->>B: 503 保存できなかった旨と入力値付きで再表示
            else 成功
                C-->>B: 303 spots へリダイレクト
            end
        end
    end
```

- 編集で対象がすでに削除されていたときは、`ManageSpotsUseCase.update` が `SpotNotFoundException` を投げ、`SpotWebExceptionHandler` が 404 の「見つかりません」画面を返す（5.4）
- 入力の誤りがあるときも重複を確かめるのは、エラーのある項目をすべて示すため（2.9）

### 地図による方位の指定（ブラウザの中）

```mermaid
stateDiagram-v2
    [*] --> NoPosition
    NoPosition --> Positioned: 地図をクリック
    Positioned --> Positioned: クリックかドラッグで位置を移す
    NoPosition --> NoPosition: 方位指定を選ぶと位置の指定を案内する
    Positioned --> PickingBearing: 方位指定を選ぶ
    PickingBearing --> Positioned: 地図をクリックして方位を反映する
    PickingBearing --> Positioned: もう一度選んで取り消す
```

- 方位指定のモードの間は、地図のクリックで位置を動かさない
- 方位の入力欄の値が 0〜359 の整数のときだけ矢印を描き、それ以外のときは矢印を消す（3.3）

## 要件のトレーサビリティ

| 要件 | 概要 | コンポーネント | インターフェース | 流れ |
|---|---|---|---|---|
| 1.1 | 地図クリックでマーカーと緯度・経度 | spot-form-map.js、base-map.js | フォームの `latitude`、`longitude` 欄 | 方位の指定 |
| 1.2 | ドラッグで緯度・経度を更新 | spot-form-map.js | 同上 | 方位の指定 |
| 1.3 | 保存して一覧を表示 | SpotFormController、ManageSpotsService | `ManageSpotsUseCase.register`、POST /spots | 登録と編集の保存 |
| 1.4 | 種別の3つの選択肢 | SpotType、form.html | `SpotType.values()` | – |
| 1.5 | 比較対象の初期値は有効 | SpotForm | `SpotForm.forNew()` | – |
| 1.6 | メモを保存 | Spot、SpotPersistenceAdapter | `SpotDraft.memo` | 登録と編集の保存 |
| 1.7 | 観測地点コードを英大文字で保存 | TideStationCode | `SpotDraft.tideStationCode` | 登録と編集の保存 |
| 1.8 | 保存の失敗でフォームを再表示 | SpotPersistenceAdapter、SpotFormController | `SpotStorageException` | 登録と編集の保存 |
| 2.1 | 名前の必須と 50 文字 | SpotForm、MaxCodePoints、SpotName | `SpotConstraints.NAME_MAX_LENGTH` | 登録と編集の保存 |
| 2.2 | 名前の重複 | ManageSpotsService、SpotPersistenceAdapter | `isNameAvailable`、`DuplicateSpotNameException` | 登録と編集の保存 |
| 2.3 | 位置の未指定 | SpotForm | `@NotNull` の緯度・経度 | 登録と編集の保存 |
| 2.4 | 日本周辺の範囲 | SpotForm、Spot | `SpotConstraints.LATITUDE_*`、`LONGITUDE_*` | 登録と編集の保存 |
| 2.5 | 種別の検証 | SpotForm | `@NotNull SpotType`、型の不一致 | 登録と編集の保存 |
| 2.6 | 方位の整数 0〜359 | SpotForm、SeawardBearing | `@Min`、`@Max`、型の不一致 | 登録と編集の保存 |
| 2.7 | メモの 1000 文字 | SpotForm、MaxCodePoints、Spot | `SpotConstraints.MEMO_MAX_LENGTH` | 登録と編集の保存 |
| 2.8 | 観測地点コードの形式 | SpotForm、TideStationCode | `SpotConstraints.TIDE_STATION_CODE_PATTERN` | 登録と編集の保存 |
| 2.9 | 全エラーを示し入力値を保持 | SpotFormController、form.html、spot-form-map.js | 422 の再表示 | 登録と編集の保存 |
| 2.10 | 観測地点の実在は確かめない | TideStationCode | 形式だけの検証 | – |
| 3.1 | 方位の定義 | SeawardBearing、geo.js | `seawardBearingDeg` | – |
| 3.2 | 方位の説明と例 | form.html、i18n/spots.properties | – | – |
| 3.3 | 方位の矢印 | spot-form-map.js | 方位の入力欄の `input` イベント | 方位の指定 |
| 3.4 | 地図のクリックで方位を算出 | spot-form-map.js、geo.js | `initialBearingDeg` | 方位の指定 |
| 3.5 | 位置が未指定なら案内 | spot-form-map.js | – | 方位の指定 |
| 4.1 | 名前順の一覧と各属性 | SpotListController、FindSpotsService、SpotOrder、list.html | `FindSpotsUseCase.findAll` | – |
| 4.2 | 全マーカーが収まる地図 | spot-list-map.js、SpotMapMarker | `data-spots` の JSON | – |
| 4.3 | マーカーのポップアップ | spot-list-map.js | `SpotMapMarker.editPath` | – |
| 4.4 | 0件のときの案内と日本全体 | list.html、base-map.js | `JAPAN_BOUNDS` | – |
| 4.5 | 比較対象フラグの切り替え | SpotListController、comparison-toggle.html | `ManageSpotsUseCase.changeComparisonTarget`、PUT /spots/{id}/comparison-target | – |
| 4.6 | 他の利用者の変更が見える | SpotPersistenceAdapter、PostgreSQL | 要求ごとに DB から読む | – |
| 5.1 | 現在の値のフォームと地図 | SpotFormController、form.html、spot-form-map.js | GET /spots/{id}/edit | – |
| 5.2 | 編集の検証と保存 | SpotFormController、ManageSpotsService | `ManageSpotsUseCase.update` | 登録と編集の保存 |
| 5.3 | 観測地点コードの解除 | SpotForm、ManageSpotsService | 空欄 → `null` | 登録と編集の保存 |
| 5.4 | 編集対象がない | ManageSpotsService、SpotWebExceptionHandler、not-found.html | `SpotNotFoundException` | 登録と編集の保存 |
| 5.5 | 自分の名前は重複にしない | ManageSpotsService、SpotRepository | `existsByName(name, excluding)` | 登録と編集の保存 |
| 6.1 | 削除の確認 | list.html、form.html | `hx-confirm` | – |
| 6.2 | 削除して一覧と地図から除く | SpotListController | DELETE /spots/{id}、`HX-Redirect` | – |
| 6.3 | 確認の取り消し | htmx | 要求を送らない | – |
| 6.4 | 削除対象がない | SpotListController、SpotNotice | `HX-Redirect: /spots?notice=not-found` | – |
| 7.1 | 全件の一覧を提供 | FindSpotsUseCase、SpotView | `findAll()` | – |
| 7.2 | 比較対象だけの一覧 | FindSpotsUseCase | `findComparisonTargets()` | – |
| 7.3 | 識別子で1件 | FindSpotsUseCase | `findById(SpotId)` | – |
| 7.4 | 該当なしを明示 | FindSpotsUseCase | `Optional.empty()` | – |
| 7.5 | 種別の識別子と表記 | SpotType | `id()`、`label()` | – |
| 7.6 | 観測地点コードを入力どおりに | SpotView | `@Nullable String tideStationCode` | – |
| 7.7 | 読み取り専用 | SpotView | 不変の record、変更不可の List | – |
| 8.1 | 共通ヘッダー | layout.html、NavigationRegistry | `NavigationItem` | – |
| 8.2 | フッターの3つの出典 | layout.html | – | – |
| 8.3 | 地図上の OSM の出典 | base-map.js | Leaflet の attribution | – |
| 8.4 | 必要なタイルだけ取得 | base-map.js | 標準の TileLayer | – |
| 8.5 | 初回起動で保存領域を用意 | Flyway、V1__create_spot.sql、compose.yaml | – | – |
| 8.6 | 再起動しても保持 | PostgreSQL、compose.yaml の名前付きボリューム | – | – |
| 8.7 | トップページは一覧 | HomeController、LetsFishingWebProperties | GET / → /spots | – |
| 8.8 | 認証なし | （Spring Security を入れない） | – | – |
| 8.9 | 存在しない画面 | error/404.html、GlobalExceptionHandler | – | – |
| 8.10 | 後続の画面も同じ骨格 | layout.html、NavigationRegistry | `layout(title, content, scripts)` | – |

## コンポーネントとインターフェース

| コンポーネント | 層 | 役割 | 要件 | 主な依存 | 契約 |
|---|---|---|---|---|---|
| FindSpotsUseCase / FindSpotsService | spots の公開 API / application | 釣り場の読み取り | 4.1、4.6、7.1〜7.7 | SpotRepository (P0) | Service |
| ManageSpotsUseCase / ManageSpotsService | spots の公開 API / application | 登録・編集・切り替え・削除 | 1.3、1.6、1.7、2.2、4.5、5.2〜5.5、6.2、6.4 | SpotRepository (P0) | Service |
| Spot と値オブジェクト | spots の domain | 不変条件、正規化、並び順 | 1.7、2.1、2.4、2.6、2.7、2.8、2.10、3.1、4.1 | SpotConstraints (P0) | State |
| SpotRepository / SpotPersistenceAdapter | application / adapter/out | 保存と読み出し、例外の変換 | 1.8、2.2、4.6、8.5、8.6 | PostgreSQL (P0) | Service |
| SpotFormController、SpotForm | adapter/in/web | フォームの表示、検証、保存 | 1.3〜1.8、2.1〜2.9、5.1〜5.4 | ManageSpotsUseCase (P0)、FindSpotsUseCase (P0) | API |
| SpotListController | adapter/in/web | 一覧、切り替え、削除 | 4.1〜4.5、6.1〜6.4 | FindSpotsUseCase (P0)、ManageSpotsUseCase (P0) | API |
| SpotWebExceptionHandler | adapter/in/web | spots の業務例外の画面 | 5.4、6.4 | – | API |
| 共通レイアウトと NavigationRegistry | core | 骨格、ナビ、出典 | 8.1、8.2、8.10 | – | State |
| HomeController、エラー画面、GlobalExceptionHandler、RequestIdFilter | core | トップ、404、5xx、要求 ID | 8.7、8.9 | – | API |
| 地図の JavaScript（base-map、geo、spot-form-map、spot-list-map） | ブラウザ | 地図の操作と表示 | 1.1、1.2、2.9、3.3〜3.5、4.2〜4.4、8.3、8.4 | Leaflet (P0)、OSM タイル (P1) | – |
| htmx-setup.js | ブラウザ | htmx の応答の扱い | 4.5、6.2 | htmx (P0) | – |
| スキーマとプロジェクトの土台 | 資源 / ビルド | DB の初期化、ローカル環境、検査 | 8.5、8.6、8.8 | PostgreSQL (P0) | Batch |

### spots の公開 API

#### FindSpotsUseCase

| 項目 | 内容 |
|---|---|
| 役割 | 他のモジュールと自分の画面に、釣り場を読み取り専用で提供する |
| 要件 | 4.1、4.6、7.1、7.2、7.3、7.4、7.5、7.6、7.7 |

**責務と制約**
- 結果は常に名前順（`SpotOrder`）。`findComparisonTargets` は `findAll` を比較対象フラグで絞ったもので、並び順も同じ
- 要求ごとに DB から読む。アプリのメモリにキャッシュしない（4.6、ECS のタスクが複数になっても一致させる）
- 観測地点コードの実在の確認や最寄りの地点の選択は行わない（7.6）

**依存**
- 呼ばれる側: spots の Web アダプタ、spot-comparison の出力アダプタ（将来）、marine-conditions は呼ばない（P0）
- 呼ぶ側: SpotRepository（P0）

**契約**: Service [x] / API [ ] / Event [ ] / Batch [ ] / State [ ]

##### サービスのインターフェース
```java
package com.letsfishing.spots;

@PrimaryPort
@NamedInterface("query")   // 他のモジュールに渡すのはこの型と SpotView、SpotId、SpotType だけ
public interface FindSpotsUseCase {
    /** すべての釣り場を名前順で返す。0件なら空のリスト。 */
    List<SpotView> findAll();

    /** 比較対象フラグが有効な釣り場だけを、findAll と同じ順で返す。 */
    List<SpotView> findComparisonTargets();

    /** 該当がなければ Optional.empty() を返す（例外にしない）。 */
    Optional<SpotView> findById(SpotId id);
}

@NamedInterface("query")
public record SpotView(
        SpotId id,
        String name,                       // 前後の空白を除いたもの
        Coordinates location,              // core の値。緯度・経度（度）
        SpotType type,
        int seawardBearingDeg,             // 0〜359。岸から海へ向かう方向、北 0°・時計回り
        @Nullable String memo,             // 未入力なら null
        boolean comparisonTarget,
        @Nullable String tideStationCode)  // 英大文字 2 文字。上書きがなければ null
{}

@NamedInterface("query")
public record SpotId(UUID value) {
    public static SpotId generate();
    public static SpotId parse(String text);   // 形式が誤りなら IllegalArgumentException
}

@NamedInterface("query")
public enum SpotType {
    BREAKWATER("breakwater", "堤防"),
    ROCKY("rocky", "磯"),
    SURF("surf", "サーフ");
    public String id();      // 表示言語に依存しない識別子
    public String label();   // 日本語の表記
}
```
- 事前条件: なし
- 事後条件: 返すリストは変更できない（`List.copyOf`）。要素は不変の record（7.7）
- 不変条件: `SpotView` の各値は、保存した時点の業務ルールを満たしていたもの。その後に業務ルールが変わっても、保存済みの釣り場はそのまま返す（下の「Spot と値オブジェクト」を参照）
- 境界の検査: `ModularityTest` で、`spots::query` に含まれる型が上の4つだけであることを確かめる

#### ManageSpotsUseCase

| 項目 | 内容 |
|---|---|
| 役割 | 釣り場の登録・編集・比較対象の切り替え・削除と、名前の使用可否の判定 |
| 要件 | 1.3、1.6、1.7、2.2、4.5、5.2、5.3、5.4、5.5、6.2、6.4 |

**責務と制約**
- 1回の呼び出しを1つのトランザクションにする（`jakarta.transaction.Transactional`）
- 名前の重複は前後の空白を除いた完全一致で判定する。編集では自分自身を除く（5.5）
- `ManageSpotsUseCase`、`SpotDraft`、`SpotConstraints`、業務例外、`SpotStorageException` は名前付きインターフェース `spots::query` に含めない。他のモジュールからは使えない
- メモが空白だけなら `null`、観測地点コードが空なら `null`（上書きの解除、5.3）

**依存**
- 呼ばれる側: SpotFormController、SpotListController（P0）
- 呼ぶ側: SpotRepository（P0）

**契約**: Service [x] / API [ ] / Event [ ] / Batch [ ] / State [ ]

##### サービスのインターフェース
```java
package com.letsfishing.spots;

@PrimaryPort
public interface ManageSpotsUseCase {
    /** @throws DuplicateSpotNameException 名前が重複している
     *  @throws SpotStorageException 保存先の障害 */
    SpotId register(SpotDraft draft);

    /** @throws SpotNotFoundException 対象がない
     *  @throws DuplicateSpotNameException 名前が重複している（自分自身は除く）
     *  @throws SpotStorageException 保存先の障害 */
    void update(SpotId id, SpotDraft draft);

    /** @throws SpotNotFoundException 対象がない */
    SpotView changeComparisonTarget(SpotId id, boolean comparisonTarget);

    /** @throws SpotNotFoundException 対象がない */
    void delete(SpotId id);

    /** 前後の空白を除いた名前が、excluding 以外の釣り場で使われていなければ true。 */
    boolean isNameAvailable(String name, @Nullable SpotId excluding);
}

/** 入力アダプタで検証を通った値。ドメインの生成で不変条件を再確認する。 */
public record SpotDraft(
        String name,
        Coordinates location,
        SpotType type,
        int seawardBearingDeg,
        @Nullable String memo,
        boolean comparisonTarget,
        @Nullable String tideStationCode) {}

public final class SpotConstraints {
    public static final int NAME_MAX_LENGTH = 50;
    public static final int MEMO_MAX_LENGTH = 1000;
    public static final String LATITUDE_MIN = "20", LATITUDE_MAX = "46";     // 注釈で使うため文字列
    public static final String LONGITUDE_MIN = "122", LONGITUDE_MAX = "154";
    public static final int BEARING_MIN_DEG = 0, BEARING_MAX_DEG = 359;
    public static final String TIDE_STATION_CODE_PATTERN = "^[A-Za-z0-9]{2}$";
}

public final class SpotNotFoundException extends BusinessException {      // code: spots.not-found
    public SpotNotFoundException(SpotId id);
}
public final class DuplicateSpotNameException extends BusinessException { // code: spots.duplicate-name
    public DuplicateSpotNameException(String name);
}
/** 保存先（DB）の障害。業務例外ではない。保存フォームだけが捕まえて再表示する。 */
public final class SpotStorageException extends RuntimeException {
    public SpotStorageException(String message, Throwable cause);
}
```
- 事前条件: `SpotDraft` は入力アダプタの検証を通っている。通っていない値はドメインの生成で `IllegalArgumentException`（想定外の失敗）になる
- 事後条件: `register` は新しい `SpotId` を返す。`update` と `changeComparisonTarget` はコミット後に他の利用者の読み取りに反映される（4.6）

**実装メモ**
- 連携: `ManageSpotsService` は `config/SpotsConfig` で `@Bean` として生成する。`@Transactional` の代理（CGLIB）のため、クラスと公開メソッドを `final` にしない
- 検証: 重複の判定は `SpotRepository.existsByName` で行い、最後の砦として DB の一意制約を使う
- リスク: 同時に編集したときは後勝ち（research.md の判断）

### spots の domain

#### Spot と値オブジェクト

| 項目 | 内容 |
|---|---|
| 役割 | 釣り場の集約。値の正規化と不変条件を守る |
| 要件 | 1.7、2.1、2.4、2.6、2.7、2.8、2.10、3.1、4.1 |

**責務と制約**
- `Spot`（record）: `SpotId id`、`SpotName name`、`Coordinates location`、`SpotType type`、`SeawardBearing seawardBearing`、`@Nullable String memo`、`boolean comparisonTarget`、`@Nullable TideStationCode tideStationCode`
  - 生成の経路を2つに分け、検査する範囲を変える

    | 経路 | 使う場所 | 検査すること |
    |---|---|---|
    | `Spot.register(SpotId, SpotDraft)`、`spot.revise(SpotDraft)` | ユースケース（登録・編集） | 構造上の制約に加え、業務ルール（名前 1〜50 文字、位置が日本周辺＝緯度 20〜46・経度 122〜154（両端を含む）、メモ 1000 文字以下、観測地点コードの形式） |
    | `Spot.restore(...)` | 永続化アダプタ（DB からの読み出し） | 構造上の制約だけ（名前が空でない、座標が地球上の範囲、方位 0〜359、観測地点コードが英大文字 2 文字か `null`） |

  - こうしておくと、業務ルール（範囲や上限）を後で狭めても、保存済みの行の読み出しが失敗しない。ルールに合わなくなった釣り場は、次に編集したときに新しいルールで検査される
  - `spot.withComparisonTarget(boolean)` は業務ルールを再検査しない（フラグだけを変える）。`spot.toView()` で `SpotView` に変える
- `SpotName`: 前後の空白を `String.strip()`（全角スペース U+3000 を含む `Character.isWhitespace` の空白）で除く。登録・編集では 1〜50 文字（コードポイント）
- `SeawardBearing`: 0〜359 の整数度（北 0°、時計回り、岸から海へ向かう方向）
- `TideStationCode`: `String.strip()` で前後の空白を除いた英数字 2 文字を英大文字に揃える。実在は確かめない（2.10）
- `SpotOrder.BY_NAME`: `Collator.getInstance(Locale.JAPANESE)` で名前を比べ、同じなら識別子で比べる
- 違反は `IllegalArgumentException`（入力アダプタの検証を通った後では起こらない想定）

**契約**: Service [ ] / API [ ] / Event [ ] / Batch [ ] / State [x]

##### 状態の管理
- 状態のモデル: 登録 → 編集・切り替え（何度でも） → 削除。削除は物理削除
- 永続化と整合性: 1つの釣り場が1つの集約。集約の間に参照はない
- 同時実行: 後勝ち。名前の一意性だけは DB の一意制約で守る

### spots の application と永続化

#### SpotRepository / SpotPersistenceAdapter

| 項目 | 内容 |
|---|---|
| 役割 | 釣り場の保存・読み出し・削除。技術の例外を出力 port の約束に変える |
| 要件 | 1.8、2.2、4.6、5.5、8.5、8.6 |

**責務と制約**
- `spot` テーブルだけを読み書きする。JPA のエンティティはアダプタの外に出さない
- DB から読んだ行は `Spot.restore` でドメインに戻す（業務ルールは再検査しない）
- `save` は `saveAndFlush` で SQL をすぐに流す。一意制約（`spot_name_key`）の違反は `DuplicateSpotNameException`、その他の `DataAccessException` は `SpotStorageException` に変える
- 読み出しの `DataAccessException` は変換しない（想定外の失敗として共通のハンドラで 5xx にする）

**依存**
- 呼ばれる側: FindSpotsService、ManageSpotsService（P0）
- 外部: PostgreSQL 17（P0）、Spring Data JPA（P0）

**契約**: Service [x] / API [ ] / Event [ ] / Batch [ ] / State [ ]

##### サービスのインターフェース
```java
package com.letsfishing.spots.application;

@SecondaryPort
public interface SpotRepository {
    List<Spot> findAll();                                   // 並び順は約束しない
    Optional<Spot> findById(SpotId id);
    boolean existsByName(SpotName name, @Nullable SpotId excluding);
    /** 新規なら追加、既存なら上書き。
     *  @throws DuplicateSpotNameException 一意制約の違反
     *  @throws SpotStorageException その他の保存の失敗 */
    void save(Spot spot);
    /** 削除したら true、対象がなければ false。 */
    boolean deleteById(SpotId id);
}
```

### spots の Web アダプタ

#### SpotFormController と SpotForm

| 項目 | 内容 |
|---|---|
| 役割 | 新規・編集のフォームの表示、入力の検証、保存、エラーの再表示 |
| 要件 | 1.3、1.4、1.5、1.6、1.7、1.8、2.1〜2.9、5.1、5.2、5.3、5.4 |

**責務と制約**
- 業務判断を持たない。検証は Bean Validation、重複の判定は `ManageSpotsUseCase.isNameAvailable` に任せる
- `@InitBinder` で `name` と `tideStationCode` の前後の空白を `String.strip()` で除き、空文字を `null` にする（ドメインと同じ空白の定義にそろえる。全角スペースも除く）。メモは入力のまま受け取る
- 入力の誤り（重複を含む）は 422、`SpotStorageException` は 503 でフォームを再表示する。どちらも入力した値（緯度・経度・方位を含む）をフォームに戻す（2.9、1.8）
- `SpotStorageException` を捕まえたときだけ、ここで ERROR のログを1回出す（要求 ID は MDC に入っている）
- 成功したら `303 See Other` で `/spots` へ相対リダイレクトする

**契約**: Service [ ] / API [x] / Event [ ] / Batch [ ] / State [ ]

##### API の契約
| メソッド | パス | 要求 | 応答 | エラー |
|---|---|---|---|---|
| GET | /spots/new | – | 200 `spots/form`（比較対象は有効、地図は日本全体） | – |
| POST | /spots | フォーム（下表） | 303 → /spots | 422 入力の誤り・重複、503 保存の失敗 |
| GET | /spots/{id}/edit | – | 200 `spots/form`（現在の値、マーカーと矢印） | 404 見つからない（不正な識別子を含む） |
| POST | /spots/{id} | フォーム（下表） | 303 → /spots | 404、422、503 |

**フォームの項目（`SpotForm`）**

| 項目 | 型 | 検証 | エラーの文言のキー |
|---|---|---|---|
| name | String | `@NotNull`、`@MaxCodePoints(NAME_MAX_LENGTH)` | `spots.name.required`、`spots.name.too-long`、`spots.name.duplicate` |
| latitude | Double | `@NotNull`、`@DecimalMin(LATITUDE_MIN)`、`@DecimalMax(LATITUDE_MAX)` | `spots.location.required`、`spots.location.out-of-japan` |
| longitude | Double | 同上（経度の範囲） | 同上 |
| type | SpotType | `@NotNull`、列挙にない値は型の不一致 | `spots.type.invalid` |
| seawardBearingDeg | Integer | `@NotNull`、`@Min(0)`、`@Max(359)`、整数でない値は型の不一致 | `spots.bearing.invalid` |
| memo | String | `@MaxCodePoints(MEMO_MAX_LENGTH)` | `spots.memo.too-long` |
| comparisonTarget | boolean | – （新規の初期値は true） | – |
| tideStationCode | String | `@Pattern(TIDE_STATION_CODE_PATTERN)`（`null` は通す） | `spots.tide-station-code.invalid` |

- 緯度と経度のエラーは、地図の近くの1か所にまとめて表示する（2.3、2.4）
- 型の不一致（`typeMismatch`）の文言も `i18n/spots.properties` に置く（例: `typeMismatch.spotForm.seawardBearingDeg`）

#### SpotListController

| 項目 | 内容 |
|---|---|
| 役割 | 一覧と地図の表示、比較対象フラグの切り替え、削除 |
| 要件 | 4.1、4.2、4.3、4.4、4.5、6.1、6.2、6.3、6.4 |

**責務と制約**
- 一覧は `FindSpotsUseCase.findAll()` の結果を、名前・種別（日本語）・方位・比較対象・観測地点コード（あれば）の列で表示する
- 地図のマーカーの情報は `SpotMapMarker`（識別子、名前、緯度、経度、種別の表記、方位、編集画面のパス）の JSON にし、Thymeleaf で地図の要素の `data-spots` 属性に入れる（HTML のエスケープが効く）
- 告知（`notice=deleted` / `not-found`）は列挙 `SpotNotice` で受け取る。知らない値は無視する

**契約**: Service [ ] / API [x] / Event [ ] / Batch [ ] / State [ ]

##### API の契約
| メソッド | パス | 要求 | 応答 | エラー |
|---|---|---|---|---|
| GET | /spots | `notice`（任意） | 200 `spots/list` | – |
| PUT | /spots/{id}/comparison-target | `comparisonTarget=true\|false`（htmx、`hx-vals` で反転した値を送る） | 200 `spots/fragments/comparison-toggle` | 404 同じ形の部分 HTML（見つからない旨と再読み込みの操作） |
| DELETE | /spots/{id} | htmx（`hx-confirm` で確認したあと） | 200、`HX-Redirect: /spots?notice=deleted` | 対象がなければ 200、`HX-Redirect: /spots?notice=not-found` |

- 削除の確認（6.1、6.3）は htmx の `hx-confirm` によるブラウザの確認ダイアログで行う。取り消したときは要求を送らない
- 削除は一覧の各行と編集画面の両方に置く。削除のあとは一覧を読み直すので、地図からもマーカーが消える（6.2）

#### SpotWebExceptionHandler

- `@ControllerAdvice(assignableTypes = {SpotFormController.class, SpotListController.class})`
- `SpotNotFoundException` と、`{id}` が UUID として読めない場合（`MethodArgumentTypeMismatchException`）を 404 にする。htmx の要求なら `spots/fragments/comparison-toggle` の「見つからない」形、そうでなければ `spots/not-found`（一覧への導線つき）を返す（5.4）
- `DuplicateSpotNameException` はコントローラーの中で扱うので、ここでは扱わない

### core

#### 共通レイアウト（layout.html）と NavigationRegistry

| 項目 | 内容 |
|---|---|
| 役割 | すべての画面の骨格、ナビゲーション、出典の表示 |
| 要件 | 8.1、8.2、8.10 |

**責務と制約**
- `layout(title, content, scripts)` のフラグメント。後続の画面は `th:replace="~{layout :: layout(~{::title}, ~{::main}, ~{::scripts})}"` の形で使う（`scripts` は省略できる）
- ヘッダー: アプリ名（トップへのリンク）と、`${@navigationRegistry.items()}` のリンク
- フッター: 次の3つを常に出す（8.2）
  - 「© OpenStreetMap contributors」（https://www.openstreetmap.org/copyright へのリンク）
  - 「Weather data by Open-Meteo.com」（https://open-meteo.com/ へのリンク）と「CC BY 4.0」（https://creativecommons.org/licenses/by/4.0/ へのリンク）
  - 「出典：気象庁ホームページ（潮位表）を加工して作成」
- `<head>` で htmx、`htmx-setup.js`、`app.css` を読み込む。Leaflet は地図のある画面だけが `scripts` で読み込む

```java
package com.letsfishing.core.web;

public record NavigationItem(String label, String path, int order) {}

public final class NavigationRegistry {
    public NavigationRegistry(List<NavigationItem> items);  // Spring が全 Bean を渡す
    public List<NavigationItem> items();                     // order の昇順
}
```
- `spots` は `SpotsConfig` で `new NavigationItem("釣り場", "/spots", 10)` を登録する

#### HomeController、エラー画面、GlobalExceptionHandler、RequestIdFilter

| 項目 | 内容 |
|---|---|
| 役割 | トップページ、存在しない画面、想定外の失敗、要求 ID |
| 要件 | 8.7、8.9（あわせて steering の error-handling.md） |

- `HomeController`: `GET /` を `letsfishing.web.home-path`（既定 `/spots`）へ相対リダイレクトする（8.7）。`core` は `spots` の型に依存しない
- `error/404.html`: Spring Boot の既定のエラー処理（`BasicErrorController`）が、存在しない画面のときに描く。共通レイアウトの中に「ページが見つかりません」とトップへの導線を出す（8.9）
- `GlobalExceptionHandler`: `@ControllerAdvice` の最も低い優先度で `Exception` を受け、ERROR のログ（スタックトレース付き）を1回出し、500 を返す。htmx の要求（`HX-Request` ヘッダー）なら `fragments/error-panel`、そうでなければ `error/5xx` を描き、要求 ID だけを表示する。Spring MVC の 4xx の例外（`ErrorResponse` を実装するもの）は扱わず、既定の処理に任せる
- `RequestIdFilter`: `X-Amzn-Trace-Id` があればそれを、なければ新しい UUID を MDC の `requestId` と要求の属性に入れる。要求が終わったら MDC から消す
- `htmx-setup.js`: `htmx.config.responseHandling` を「204 は差し替えない、2xx・404・409・422 は差し替える、5xx はエラーとして差し替える、その他はエラーで差し替えない」にする。`htmx:sendError` を受けて、要求の差し替え先に `fragments/error-panel` と同じ見た目のメッセージと再読み込みの操作を出す

### ブラウザの部品（概要だけ）

| 部品 | 役割 | 要件 |
|---|---|---|
| `core/base-map.js` | `createBaseMap(element)` で Leaflet の地図を作る。タイルは `https://tile.openstreetmap.org/{z}/{x}/{y}.png`（最大ズーム 19）、出典「© OpenStreetMap contributors」。`JAPAN_BOUNDS`（緯度 20〜46、経度 122〜154）を表示する関数を持つ。先読みのプラグインは使わない | 8.3、8.4、4.4 |
| `spots/geo.js` | `initialBearingDeg(from, to)`: 大圏の初期方位を整数に丸め、0〜359 に収める | 3.1、3.4 |
| `spots/spot-form-map.js` | フォームの値から地図の状態を作る（再表示でもマーカーと矢印を戻す）。クリックとドラッグで緯度・経度（小数第6位まで）を更新し、緯度・経度の入力欄を直接変えたときもマーカーを動かす。方位の入力に合わせて矢印（回転させた `DivIcon`）を描き直す。方位指定のモードを持ち、位置が未指定なら案内を出して方位を変えない | 1.1、1.2、2.9、3.3、3.4、3.5、5.1 |
| `spots/spot-list-map.js` | `data-spots` の JSON からマーカーを置く。1件以上なら全マーカーが収まる範囲（1件ならその地点をズーム 12）、0件なら日本全体を表示する。ポップアップは DOM と `textContent` で作り、名前・種別・方位・編集画面へのリンクを出す | 4.2、4.3、4.4 |

- E2E テストのために、地図の状態（マーカーの有無、矢印の角度、案内の表示）を DOM の `data-*` 属性にも反映する

## データモデル

### ドメインモデル
- 集約は `Spot` の1つだけ。集約の間の参照はない
- 登録・編集の業務ルール: 名前は 1〜50 文字で一意（一意性は保存時に確かめる）、位置は日本周辺、メモは 1000 文字以下
- 常に守る構造上の制約: 名前が空でない、座標が地球上の範囲、方位は 0〜359、観測地点コードは英大文字 2 文字か `null`（DB の制約と同じ範囲）
- ドメインイベントは持たない（他のモジュールは要求のたびに読み取る）

### 物理データモデル（`V1__create_spot.sql`）

| 列 | 型 | 制約 | 対応する値 |
|---|---|---|---|
| id | uuid | PRIMARY KEY | `SpotId` |
| name | varchar(50) | NOT NULL、UNIQUE（`spot_name_key`） | `SpotName`（前後の空白を除いたもの） |
| latitude | double precision | NOT NULL、CHECK -90〜90 | `Coordinates.latitude` |
| longitude | double precision | NOT NULL、CHECK -180〜180 | `Coordinates.longitude` |
| spot_type | varchar(20) | NOT NULL、CHECK IN ('BREAKWATER', 'ROCKY', 'SURF') | `SpotType` の定数名 |
| seaward_bearing_deg | smallint | NOT NULL、CHECK 0〜359 | `SeawardBearing` |
| memo | varchar(1000) | NULL 可 | メモ |
| comparison_target | boolean | NOT NULL、DEFAULT true | 比較対象フラグ |
| tide_station_code | varchar(2) | NULL 可 | `TideStationCode` |

- 日本周辺の範囲は業務ルールなので DB の CHECK には入れず、ドメインと入力の検証で守る（範囲を変えるときにマイグレーションを要らなくする）
- 名前順の並びはアプリで行うので、名前の索引は一意制約のものだけで足りる
- 今後の列の追加・削除は、後方互換のマイグレーションの手順（deployment.md、ADR-0016）に従う

## 設定

| キー | 値 | 理由 |
|---|---|---|
| `spring.profiles.default` | `local` | `./gradlew bootRun` だけで起動できる（8.5） |
| `spring.jpa.open-in-view` | `false` | architecture.md |
| `spring.jpa.hibernate.ddl-auto` | `validate` | スキーマは Flyway で作り、ずれは起動時に見つける |
| `spring.messages.basename` | `i18n/core,i18n/spots` | 文言をモジュールごとに分ける。後続のモジュールはここに1つ足す |
| `server.tomcat.use-relative-redirects` | `true` | deployment.md（CloudFront の背後） |
| `server.shutdown` | `graceful` | deployment.md |
| `server.error.include-stacktrace`、`include-message` | `never` | error-handling.md |
| `management.endpoint.health.probes.enabled` | `true` | ALB のヘルスチェック（`/actuator/health/readiness`） |
| `logging.structured.format.console`（prod） | `ecs` | 構造化ログ（JSON）。`requestId` を含める |
| `letsfishing.web.home-path` | `/spots` | トップページの遷移先（8.7） |

- ローカル（`local`）: `spring-boot-docker-compose` が `compose.yaml` の PostgreSQL を起動して接続する。データは名前付きボリュームに残る（8.6）
- 本番（`prod`）: DB の接続先と資格情報は環境変数（ECS のタスク定義の `secrets`）から受け取る

## エラー処理

### 方針
steering の error-handling.md に従う。この機能に固有の点だけを書く。

| 場面 | 分類 | 応答 | ログ |
|---|---|---|---|
| フォームの入力の誤り（2.1、2.3〜2.8） | 入力の誤り | 422、全項目のエラーと入力値付きでフォームを再表示 | なし |
| 名前の重複（2.2） | 業務ルールの違反 | 422、名前欄のエラーとして再表示（他の入力の誤りとまとめて出す） | DEBUG |
| 編集・切り替え・削除の対象がない（5.4、6.4） | 業務ルールの違反 | 404 の画面か部分 HTML。削除だけは一覧へ移って告知を出す | DEBUG |
| 保存の失敗（1.8） | 想定外の失敗（例外として扱う） | 503、「保存できませんでした」と入力値付きでフォームを再表示 | ERROR（フォームのコントローラーで1回） |
| 入力の誤りの再表示の途中での読み出しの失敗（名前の使用可否の判定、編集の再表示での読み直し） | 想定外の失敗 | 500、共通のエラー画面（読み出しの失敗は変換しない方針どおり。1.8 は保存の失敗だけを対象にする） | ERROR（共通のハンドラで1回） |
| 値の型が合わない、UTF-8 として読めない値 | 入力の誤り | 400、共通レイアウトの `error/4xx`（core の共通のハンドラ） | DEBUG |
| 読み出しの失敗、その他の例外 | 想定外の失敗 | 500、共通のエラー画面か部分 HTML（要求 ID だけ） | ERROR（共通のハンドラで1回） |
| 存在しない画面（8.9） | – | 404、共通レイアウトの中の案内 | なし |

- 名前の重複は error-handling.md の表では 409 だが、フォームの再表示をほかの入力の誤りと同じ扱いにするため 422 にする（1つの応答に複数の項目のエラーをまとめて出す、2.9）
- 保存の失敗だけは共通のハンドラに任せず、フォームを再表示する（要件 1.8。research.md の判断を参照）

### 監視
- 釣り場のメモの本文はログに出さない（error-handling.md）
- ERROR は、保存の失敗と想定外の失敗だけで出る。ALB の 5xx のアラームで気づける

## テスト戦略

### 単体テスト（Spring を起動しない）
- `SpotName`: 前後の空白（全角スペースを含む）を除く、0文字と51文字（絵文字を含む、コードポイントで数える）を拒否する（2.1、2.2）
- `TideStationCode`: `"ab"` を `"AB"` に揃える、3文字や記号を拒否する、実在しないコードも受け付ける（1.7、2.8、2.10）
- `Spot`: 登録では日本周辺の範囲の両端（20、46、122、154）を受け付け、外を拒否する。メモ 1000 文字を受け付け 1001 文字を拒否する（2.4、2.7）。`Spot.restore` は日本周辺の外の座標や 1001 文字のメモでも復元できる（業務ルールを後で変えても保存済みの釣り場を読める、8.6）
- `SpotOrder`: 日本語の名前を決まった順に並べ、同じ名前の順位は識別子で決まる（4.1、7.2）
- `ManageSpotsService`（フェイクの `SpotRepository`）: 重複で `DuplicateSpotNameException`、編集で自分の名前は重複にしない、観測地点コードの空欄で上書きを解除する、存在しない識別子で `SpotNotFoundException`、メモが空白だけなら `null`（2.2、5.3、5.4、5.5、6.4）
- `FindSpotsService`: 比較対象だけの一覧が全件と同じ順で絞られている、存在しない識別子で `Optional.empty()`、返したリストを変更できない（7.2、7.4、7.7）

### 結合テスト
- `SpotPersistenceAdapterTest`（Testcontainers の PostgreSQL 17）: 空の DB に Flyway のマイグレーションが通る（8.5）。保存・上書き・削除・`existsByName` の除外が動く。同じ名前を2件保存すると `DuplicateSpotNameException` になる（2.2）
- 再起動しても保持すること（8.6）: 同じコンテナに対してアプリのコンテキストを2回起動し、1回目に保存した釣り場を2回目に読める
- `SpotFormControllerTest`（`@WebMvcTest`）: 複数の項目の入力の誤りと重複が同時に 422 で表示され、入力値（緯度・経度・方位を含む）が残る（2.1〜2.9）。`SpotStorageException` で 503 とメッセージと入力値（1.8）。存在しない識別子の編集で 404 と一覧への導線（5.4）。新規の比較対象の初期値（1.5）。種別の3つの選択肢（1.4）。方位の説明の表示（3.2）
- `SpotListControllerTest`（`@WebMvcTest`）: 名前順の一覧と日本語の種別、観測地点コードの表示（4.1）。0件の案内（4.4）。切り替えが部分 HTML を返す（4.5）。削除の `HX-Redirect` と、対象がないときの `notice=not-found`（6.2、6.4）。名前に `<script>` を含んでも、`data-spots` の中でエスケープされる
- `CommonLayoutTest`（`@SpringBootTest` + MockMvc）: すべての画面のフッターに3つの出典がある（8.2）。ヘッダーにナビゲーションがある（8.1）。`/` が `/spots` へリダイレクトする（8.7）。存在しない URL が共通レイアウトの 404 になる（8.9）。想定外の例外が要求 ID だけの 5xx になる
- `ModularityTest` と `HexagonalArchitectureTest`: モジュールの依存、公開 API 以外への依存、`spots::query` に含まれる型が `FindSpotsUseCase`・`SpotView`・`SpotId`・`SpotType` だけであること、ヘキサゴナルの向き、`domain` と `application` が素の Java であること

### アーキテクチャの図の生成（`./gradlew architectureDocs`）
- `ArchitectureDocumentationTest` は Spring Modulith の `Documenter` で、全モジュールの依存の図、モジュールごとの図、Application Module Canvas を `docs/architecture/generated/` に書き出す。通常の `./gradlew test` では実行せず（タグで除外）、ソースツリーを書き換えない
- `architectureDocs` タスクは、生成のあとに PlantUML で `.puml` を SVG に変換する。変換はローカルで完結させ、外部の描画サーバーは使わない（Graphviz に頼らない配置エンジンを使えるかは実装時に確かめる）
- 生成し直しても差分が出ないこと（2回続けて実行して同じ出力になること）を確かめる。CI ではプルリクエストのたびに生成し直し、差分が出たら失敗にする（ADR-0018）

### E2E テスト（Playwright for Java、`./gradlew e2eTest`）
採用の判断は ADR-0017 に記録し、tech.md の「テスト」と deployment.md の「CI/CD の流れ」に同期した。OSM のタイルの要求は Playwright で差し止め、空の画像を返す。テストからネットワークに出ない。

- **実行する場所**: ローカルでは `./gradlew e2eTest` で実行する。CI ではプルリクエストのたびに `./gradlew build` に続けて実行し、失敗したらマージしない。CI のワークフローはこの spec の対象外なので、deployment の作業への申し送りとする（「再検証が必要になる変更」を参照）
- **前提**: Docker（Testcontainers）と、Playwright のブラウザ（Chromium）。ブラウザは `e2eTest` タスクの前に Playwright の CLI で取得する
- 新規登録: 地図のクリックで緯度・経度が入り、マーカーのドラッグで更新され、保存すると一覧に出る（1.1、1.2、1.3）
- 方位: 数値の入力で矢印の角度が変わる。方位指定のモードで真南の地点をクリックすると 180 前後が入る。位置が未指定なら案内が出て方位は変わらない（3.3、3.4、3.5）
- 入力の誤りの再表示: 誤った値で保存すると、マーカーと矢印が入力した位置と方位のまま残る（2.9）
- 一覧の地図: 全マーカーが表示範囲に収まり、マーカーのポップアップに名前・種別・方位・編集へのリンクが出る。地図に OSM の出典が出る（4.2、4.3、8.3）
- 比較対象の切り替えと削除: 切り替えてもページは読み直されない。削除の確認を取り消すと何も変わらず、同意すると一覧と地図から消える（4.5、6.1、6.2、6.3）

## セキュリティ

- 認証と認可は持たない（ADR-0015、8.8）。Spring Security を入れないので CSRF の対策もない。URL を知っている人は誰でも釣り場を変更できることを前提とする
- 利用者が入力した文字列（名前、メモ）は、Thymeleaf の `th:text` と属性のエスケープで出す。地図のポップアップは `textContent` で作り、HTML として解釈しない
- SQL は JPA の引数付きの問い合わせだけを使う

## 性能

- 想定は数十件の釣り場と数人の利用者。一覧は全件を読んでからアプリで並べる
- 100件を超えて一覧の表示が遅くなったら、DB の照合順序（ICU）での並び替えか、ページ分けを検討する
