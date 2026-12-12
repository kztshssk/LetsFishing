# プロジェクト構成

> 新規プロジェクトのため、ここに書くのは採用予定の構成方針。ベースパッケージ名や詳細なパスは各 spec の design で確定させ、確定したらこのファイルと同期する。

## 構成の考え方

**機能領域ごと（feature-first）にパッケージを分け、各領域の中をレイヤーに分ける。** Gradle のモジュールは1つにし、領域の境界はパッケージと Spring Modulith の検証で守る。

roadmap の「境界の方針」に合わせて、変更される理由が異なる3つの領域をパッケージとして分ける。

- `spots`: 釣り場データ（ユーザーが入力するもの）。spot-registry が担当する
- `conditions`: 外部条件データ（取得・正規化・キャッシュ）。marine-conditions が担当する
- `comparison`: 判断支援（比較・採点・表示）。spot-comparison が担当する

アプリの起動クラス、共通レイアウト、出典フッター、時刻などの共通部品は `core` に置く。`core` は spot-registry が最初に用意する。

## ディレクトリのパターン

### 機能パッケージ
**置き場所**: `src/main/java/<ベースパッケージ>/<feature>/`
**目的**: 1つの領域に属するコントローラー、サービス、ドメインロジック、永続化、外部クライアントを1か所にまとめる
**例**: `conditions/` の中に、外部ソース別のクライアント（Forecast、Marine、気象庁潮位表）、パーサー、キャッシュ、公開サービスを置く

### 公開インターフェース（パッケージの直下）
**置き場所**: 各機能パッケージの直下
**目的**: 他の領域から呼んでよい唯一の入口。公開するサービスと、受け渡しに使う `record` だけを直下に置く。サブパッケージ（`internal` など）は領域の内部とし、他の領域から参照しない。この規約は Spring Modulith の既定の考え方に合わせている
**例**: `comparison` は `spots` の公開サービスから釣り場の一覧（座標、種別、方位）を受け取り、`conditions` の公開サービスから時間別・日別の条件データを受け取る

### 外部クライアント
**置き場所**: 担当する機能パッケージの内部（`conditions` の下など）
**目的**: HTTP の取得とパースだけを行う。`RestClient` を注入する形にし、テストで差し替えられるようにする

### テンプレートと静的ファイル
**置き場所**: `src/main/resources/templates/<feature>/`、`src/main/resources/static/<feature>/`。共通レイアウトとフッターは `templates/` 直下の共通の場所に置く
**目的**: ページ全体と、htmx で差し替える部分 HTML（Thymeleaf のフラグメント）を分ける

### DB マイグレーション
**置き場所**: `src/main/resources/db/migration/`
**目的**: Flyway のマイグレーションを1か所で管理する。テーブルは担当する領域だけが読み書きする

### テスト
**置き場所**: `src/test/java/` の下を本体と同じパッケージ構成にする。外部データのサンプルは `src/test/resources/<feature>/` にフィクスチャとして置く

## 命名規則

- **パッケージ**: すべて小文字（例: `conditions`）
- **クラス**: PascalCase。役割を接尾辞で示す（`...Controller`、`...Service`、`...Repository`、`...Entity`、`...Client`、`...Parser`）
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

import <ベースパッケージ>.spots.SpotService;          // 他領域は公開インターフェースだけを使う
import <ベースパッケージ>.conditions.HourlyConditions; // 他領域の受け渡し用 record は使ってよい
```

- 他の領域のサブパッケージ（エンティティ、リポジトリ、クライアント）は import しない

## コード構成の原則

- **依存の向き**: `comparison` → `spots` / `conditions`。逆向きの依存と、`spots` ⇄ `conditions` の相互依存は持たない。`conditions` は座標と観測地点の上書きコードを引数として受け取る。依存の向きは Spring Modulith のテストで検証する
- **純粋なドメインロジック**: スコアリング、潮回りの算出、固定長のパースは Spring や I/O に依存しないクラスにし、単体テストで検証する
- **時刻**: 内部では Asia/Tokyo のタイムゾーン付きの値（`ZonedDateTime` など）で扱う。タイムゾーンを持たない `LocalDateTime` を境界で受け渡さない。現在時刻は `Clock` を注入して取得し、テストで固定できるようにする
- **設定**: 採点のしきい値・重み、キャッシュの有効期限などは `@ConfigurationProperties` に外出しする

---
_ファイルの一覧ではなくパターンを記す。パターンに沿った新規ファイルを追加しても、このファイルの更新は不要_
