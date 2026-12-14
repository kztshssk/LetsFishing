# プロジェクト構成

> ベースパッケージは `com.letsfishing`（spot-registry で確定）。詳細なパスは各 spec の design で確定させ、確定したらこのファイルと同期する。
> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0004](../../docs/adr/0004-feature-modules-hexagonal.md)、[ADR-0005](../../docs/adr/0005-three-domains-one-way-dependency.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## 構成の考え方

**機能領域ごと（feature-first）にパッケージを分け、各領域の中をヘキサゴナル（ports & adapters）で構成する。** Gradle のモジュールは1つにし、領域の境界はパッケージと Spring Modulith の検証で守る。レイヤーと依存の規約の詳細は `architecture.md` を正本とする。

roadmap の「境界の方針」に合わせて、変更される理由が異なる3つの領域をパッケージとして分ける。

- `spots`: 釣り場データ（ユーザーが入力するもの）。spot-registry が担当する
- `conditions`: 外部条件データ（取得・正規化・キャッシュ）。marine-conditions が担当する
- `comparison`: 判断支援（比較・採点・表示）。spot-comparison が担当する

アプリの起動クラス、共通レイアウト、出典フッター、時刻などの共通部品は `core` に置く。`core` は spot-registry が最初に用意する。

## ディレクトリのパターン

### 機能パッケージ
**置き場所**: `src/main/java/com.letsfishing/<feature>/`
**目的**: 1つの領域に属するドメイン、ユースケース、アダプタ、組み立てを1か所にまとめる
**例**:
```
conditions/
├── (直下)       公開 API: 入力 port、受け渡し用の record・列挙
├── domain/      潮回りの算出、潮位表のパースなど
├── application/ ユースケースの実装と出力 port
├── adapter/
│   ├── in/web/
│   └── out/persistence/, out/external/
└── config/      Bean の組み立てと設定
```

### 公開 API（パッケージの直下）
**置き場所**: 各機能パッケージの直下
**目的**: 他の領域から呼んでよい唯一の入口。入力 port（ユースケースの `interface`）と、受け渡しに使う `record`・列挙、公開する例外、入力の上限などの定数だけを直下に置く。他の領域に渡す型は Spring Modulith の名前付きインターフェース（例: `spots::query`）に絞る。サブパッケージは領域の内部とし、他の領域から参照しない。この規約は Spring Modulith の既定の考え方に合わせている
**例**: `comparison` は自分の出力 port を通して、`spots` の入力 port から釣り場の一覧（座標、種別、方位）を、`conditions` の入力 port から時間別・日別の条件データを受け取る

### アダプタ
**置き場所**: `adapter/in/<種別>/`（`web` など）、`adapter/out/<種別>/`（`persistence`、`external`、他モジュール名）
**目的**: 技術との接点をここに閉じ込める。外部 API のクライアントは `RestClient` を注入する形にし、取得と変換だけを行う

### テンプレートと静的ファイル
**置き場所**: `src/main/resources/templates/<feature>/`、`src/main/resources/static/js/<feature>/`（共通の部品は `static/js/core/`、スタイルは `static/css/`）。共通レイアウトとフッターは `templates/` 直下の共通の場所に置く
**目的**: ページ全体と、htmx で差し替える部分 HTML（Thymeleaf のフラグメント）を分ける

### DB マイグレーション
**置き場所**: `src/main/resources/db/migration/`
**目的**: Flyway のマイグレーションを1か所で管理する。テーブルは担当する領域だけが読み書きする

### テスト
**置き場所**: `src/test/java/` の下を本体と同じパッケージ構成にする。外部データのサンプルは `src/test/resources/<feature>/` にフィクスチャとして置く

## 命名規則

- **パッケージ**: すべて小文字（例: `conditions`）
- **クラス**: PascalCase。役割を接尾辞で示す
  - 入力 port: `...UseCase`（例: `FindSpotsUseCase`）。実装は `...Service`
  - 出力 port: 役割を表す名詞（例: `SpotSource`、`TideTableFetcher`）。実装は `...Adapter`
  - アダプタ内: `...Controller`、`...JpaEntity`、`...JpaRepository`、`...Client`
  - ドメイン: 業務の用語そのもの（例: `Spot`、`TidePhase`）。技術的な接尾辞は付けない
- **受け渡し用のデータ**: `record` にし、名詞で名付ける（例: `HourlyConditions`、`SpotSummary`）
- **メソッド / 変数**: camelCase。数値には単位を付ける（`Ms`、`Cm`、`Deg`、`M`）
- **テンプレート**: kebab-case.html。部分テンプレートは `fragments/` などに分けて区別する
- **マイグレーション**: `V<番号>__<内容>.sql`（例: `V1__create_spot.sql`）
- **列挙型**: 釣り場種別などのドメイン用語は英語の定数にし、日本語の表示ラベルと対応付ける（例: `BREAKWATER`→堤防、`ROCKY`→磯、`SURF`→サーフ）

## import の扱い

```java
// ワイルドカード import は使わない。並び順は Spotless に任せる
import java.time.ZonedDateTime;

import org.springframework.stereotype.Service;

import com.letsfishing.spots.FindSpotsUseCase;      // 他領域は公開 API だけを使う（出力アダプタの中で）
import com.letsfishing.conditions.HourlyConditions; // 他領域の受け渡し用 record は使ってよい
```

- 他の領域のサブパッケージ（ドメイン、アダプタ、エンティティ）は import しない
- 他の領域の型を import してよいのは、自分の `adapter/out/<他モジュール名>/` の中だけ（詳細は `architecture.md`）

## コード構成の原則

- **依存の向き**: `comparison` → `spots` / `conditions`。逆向きの依存と、`spots` ⇄ `conditions` の相互依存は持たない。`conditions` は座標と観測地点の上書きコードを引数として受け取る。依存の向きは Spring Modulith のテストで検証する
- **素の Java の中心**: `domain` と `application` は Spring・JPA・AWS SDK に依存しない。スコアリング、潮回りの算出、固定長のパースは `domain` に置き、単体テストで検証する
- **時刻**: 内部では Asia/Tokyo のタイムゾーン付きの値（`ZonedDateTime` など）で扱う。タイムゾーンを持たない `LocalDateTime` を境界で受け渡さない。現在時刻は `Clock` を注入して取得し、テストで固定できるようにする
- **設定**: 採点のしきい値・重み、キャッシュの有効期限などは `@ConfigurationProperties` に外出しする

---
_ファイルの一覧ではなくパターンを記す。パターンに沿った新規ファイルを追加しても、このファイルの更新は不要_
