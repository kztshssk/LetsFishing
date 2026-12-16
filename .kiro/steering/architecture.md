# アーキテクチャとレイヤー規約

> 機能領域（モジュール）どうしの依存と、モジュール内のレイヤーの規約をまとめたもの。新しいモジュールやパッケージを追加するときは、ここを正本とする。
> 機能領域の分け方と命名は `structure.md`、技術選定は `tech.md`、AWS の構成は `deployment.md` を参照。新規プロジェクトのため、ここに書くのは採用予定の方針。各 spec の design で確定したら同期する。
> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0004](../../docs/adr/0004-feature-modules-hexagonal.md)、[ADR-0005](../../docs/adr/0005-three-domains-one-way-dependency.md)、[ADR-0018](../../docs/adr/0018-architecture-docs-as-code-modulith-documenter.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## アーキテクチャの方式

**機能モジュール（feature-first）× ヘキサゴナルアーキテクチャ（ports & adapters）**

- 機能ごとにトップレベルのパッケージを分け、Spring Modulith のアプリケーションモジュールとして扱う
- 各モジュールの中をヘキサゴナルで構成する。中心にドメインとユースケースを置き、画面・DB・外部 API・AWS のサービスはすべて外側のアダプタにする
- **ドメインとユースケース（application）は Spring にも AWS にも依存しない素の Java にする**。Spring はアダプタと組み立て（`config`）の中だけで使う

### この方式を選んだ理由

本プロジェクトは、会社の基幹システム開発の予行練習を兼ねる。本番で想定する次の状況に耐える型を、小さな題材で先に試す。

- **AWS の構成を、性能やコストを見て後から変えたい**: 例えば Lambda で並列数が増え、Parameter Store へのアクセスのレイテンシやコストが想定を超えた場合に、ECS への移行や設定の取得方法の変更を、アダプタと組み立ての差し替えだけで行えるようにする
- **要件定義や業務設計と並行して設計を始める**: ユースケースの入口（入力 port）と外部への依存（出力 port）を先に決め、アダプタは仮の実装やスタブのまま進められるようにする
- **外部連携と入口が増える**: 基幹システムでは、外部システムとの連携や、画面以外の入口（バッチ、API、イベント）が増えることを前提にする

ヘキサゴナルで守れるのは「技術や構成の変更がドメインに波及しないこと」まで。業務ルールが変われば、ドメインの変更は避けられない。

## モジュール間の依存ルール

```
comparison ──► spots（公開 API のみ）
comparison ──► conditions（公開 API のみ）
spots / conditions / comparison ──► core
```

| from \ to | core | spots | conditions | comparison |
|---|---|---|---|---|
| core | – | ✗ | ✗ | ✗ |
| spots | ✓ | – | ✗ | ✗ |
| conditions | ✓ | ✗ | – | ✗ |
| comparison | ✓ | 公開のみ | 公開のみ | – |

- `core` は機能モジュールに依存しない。`core` には全モジュールで共有する素の Java の値（時刻・地理の定数、共通の値オブジェクト）と、共通レイアウトなどの画面の部品を置く
- `spots` ⇄ `conditions` の相互依存は持たない。両者をつなぐデータ（座標、観測地点コード）は、`comparison` が引数で受け渡す
- 逆向きの依存（上流 → `comparison`）は追加しない
- 許可する依存は、各モジュールの `package-info.java` に `@ApplicationModule(allowedDependencies = ...)` で明示する

### 他モジュールの呼び出し方

- 他のモジュールから使ってよいのは、**各モジュールのパッケージ直下に置いた入力 port（ユースケースの `interface`）と、受け渡し用の `record`・列挙だけ**。サブパッケージはすべて非公開とする
- 呼ぶ側は、**自分の出力 port を通して**他モジュールを呼ぶ。例えば `comparison` は `SpotSource` という出力 port を自分の `application` に定義し、`comparison` の出力アダプタが `spots` の入力 port を呼んで実装する
  - こうしておくと、ドメインとユースケースは他モジュールの型に依存しない。将来モジュールを別のサービス（別の ECS サービスや Lambda）に切り出すときも、出力アダプタを HTTP 呼び出しなどに差し替えるだけで済む
- JPA のエンティティ、リポジトリ、`RestClient`、AWS SDK のクライアントを、モジュールの外にもアダプタの外にも出さない

## モジュール内の構成

| 置き場所 | 役割 | 依存してよいもの |
|---|---|---|
| モジュール直下 | 公開 API: 入力 port（ユースケースの `interface`）、受け渡し用の `record`・列挙、公開する例外 | `core`、素の Java |
| `domain` | エンティティ、値オブジェクト、ドメインサービス。パース、算出、採点などの業務ロジック | 公開 API、`core`、素の Java |
| `application` | ユースケースの実装と、出力 port（`interface`）の定義。ドメインを組み合わせ、出力 port を通して外部と話す | 上記に加え `domain` |
| `adapter/in/<種別>` | 入力アダプタ。`web`（Spring MVC、Thymeleaf、htmx）。将来は `batch`、`lambda` など | 入力 port、受け渡し用の型、Spring |
| `adapter/out/<種別>` | 出力アダプタ。`persistence`（JPA）、`external`（`RestClient` による外部 API）、`<他モジュール名>`（他モジュールの入力 port の呼び出し） | 出力 port、`domain`、Spring、JPA、AWS SDK |
| `config` | 組み立て。ユースケースの実装を Bean として生成し、出力 port の実装を受け取って結び付ける。`@ConfigurationProperties` もここに置く。アダプタ（コントローラー、永続化アダプタ）は自身に Spring のステレオタイプ注釈を付けて Bean にしてよい | すべて |

- **`domain` と `application` は素の Java にする**:
  - Spring（`org.springframework..`）、JPA（`jakarta.persistence..`）、HTTP クライアント、AWS SDK に依存しない
  - 例外として、ログの SLF4J、JSpecify の `@Nullable`、トランザクション境界の `jakarta.transaction.Transactional`（Spring が解釈する）は使ってよい
  - ユースケースの実装に `@Service` などを付けず、`config` で `@Bean` として生成する
- **ドメインモデルと JPA のエンティティは分ける**: 永続化アダプタの中で両者を変換する。JPA の都合（遅延ロード、引数なしのコンストラクタなど）をドメインに持ち込まない
- **設定値の取得もアダプタと組み立ての責務にする**: ユースケースが必要な設定は、`config` で `record` にして渡す。取得元（環境変数、Parameter Store、AppConfig）とキャッシュの仕方は、`config` と Spring の設定だけで変えられるようにする
- **現在時刻**: `java.time.Clock` をユースケースに渡す。ドメインは時刻を引数で受け取る
- **入力アダプタはビジネス判断を持たない**: 入力を受け取って入力 port を呼び、結果を画面用の形にして返すだけにする。`spring.jpa.open-in-view` は無効にする

### 例: 正しい依存と違反

```java
// comparison/application/SpotSource.java — OK: 出力 port を自分で定義する
public interface SpotSource { List<SpotSummary> findComparisonTargets(); }

// comparison/adapter/out/spots/SpotSourceAdapter.java — OK: 出力アダプタが spots の入力 port を呼ぶ
import com.letsfishing.spots.FindSpotsUseCase;

// comparison/application/CompareSpotsService.java — NG: ユースケースが他モジュールを直接呼ぶ
import com.letsfishing.spots.FindSpotsUseCase;               // 違反（出力 port を通す）

// conditions/domain/TidePhaseCalculator.java — NG: ドメインが Spring やアダプタに依存する
import org.springframework.stereotype.Component;               // 違反（domain は素の Java）
import com.letsfishing.conditions.adapter.out.persistence.TideCacheRepository; // 違反
```

## 組み立てとライフサイクル

- 機能を組み込むときは、新しいトップレベルのパッケージに `package-info.java`（`@ApplicationModule`）と `config` を置くだけにする。起動クラスや他モジュールは変更しない
- 長寿命のオブジェクト（`RestClient`、AWS SDK のクライアント、`Clock`、設定）は Spring の Bean として生成し、コンストラクタで注入する。`static` なフィールドに状態やクライアントを持たない
- 実行環境（ECS、Lambda など）を変えるときは、入力アダプタと `config` を追加・差し替えする。`domain` と `application` は変更しない
- スキーマは Flyway のマイグレーションで作る。テーブルは担当するモジュールの永続化アダプタだけが読み書きし、他モジュールのテーブルを直接参照しない（外部キーも張らない）

## テストの方針（構成に対応するもの）

- `domain` と `application` は、Spring を起動せずに単体テストする。出力 port は手書きのフェイクかモックで差し替える
- アダプタは、それぞれの技術と組み合わせて検証する。永続化アダプタは Testcontainers の PostgreSQL、外部 API のアダプタは WireMock か `MockRestServiceServer`、入力アダプタは `@WebMvcTest`
- 要件が固まる前は、出力アダプタをフェイクにしてユースケースだけを先に作ってよい

## 規約の検査

| 規約 | 検査方法 |
|---|---|
| モジュール間の依存（上の表）と公開 API 以外への依存 | Spring Modulith の `ApplicationModules.of(...).verify()` を実行するテスト |
| ヘキサゴナルの依存の向き（中心 → 外側への依存の禁止） | jMolecules の注釈（`@PrimaryPort`、`@SecondaryPort`、`@PrimaryAdapter`、`@SecondaryAdapter` など）と、ArchUnit の `JMoleculesArchitectureRules.ensureHexagonal()` |
| `domain` と `application` が素の Java であること | ArchUnit で、Spring・JPA・HTTP クライアント・AWS SDK への依存を禁止する（上の例外を除く） |
| 他モジュールを出力 port 経由で呼ぶこと | ArchUnit で、他モジュールの型への依存を `adapter/out/<他モジュール名>` にだけ許可する |

- 新しいモジュールを追加するときは、`allowedDependencies` を必ず明示し（未宣言は `ModularityTest` で失敗する）、上の検査が通ることを確認する。他モジュールへの依存は名前付きインターフェース（例: `spots::query`、`conditions::query`）で宣言する
- 他モジュールの型を参照してよいのは `adapter/out/<他モジュール名>` だけで、`config` からも参照しない（組み立ては出力 port の型で行う）
- 検査のテストは `core` の spec（spot-registry）で最初に用意し、以降のモジュールはそれに乗る
- モジュール構成の図は手書きせず、Spring Modulith の `Documenter` で `docs/architecture/generated/` に生成する（`./gradlew architectureDocs`）。モジュールや依存を変えたら、生成し直して同じ変更でコミットする

## 見直すタイミング

次の場合は、このファイルを更新する:
- 実行環境を変える（Lambda の採用、モジュールの別サービスへの切り出し）
- モジュール間の同期呼び出しが増え、依存の向きを保てなくなった（Spring Modulith のイベントによる連携を検討する）
- CRUD だけのユースケースで、ドメインモデルと JPA エンティティの変換の負担が目立つようになった（その部分だけ簡略化を検討する）

---
_created_at: 2026-12-12 — 基幹システムの予行練習という目的と、AWS の構成変更への備えを理由に、ヘキサゴナルを採用して作り直した_
