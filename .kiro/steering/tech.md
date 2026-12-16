# 技術スタック

> 2026-12-16 時点で spot-registry（`core` と `spots`）と marine-conditions（`conditions`）を実装済み。版は Gradle のビルドスクリプトを正本とし、ここには判断に影響するものだけを書く。
> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0002](../../docs/adr/0002-server-side-rendering.md)、[ADR-0003](../../docs/adr/0003-java-spring-boot.md)、[ADR-0006](../../docs/adr/0006-server-side-fetch-and-db-cache.md)、[ADR-0007](../../docs/adr/0007-tide-source-separation.md)、[ADR-0010](../../docs/adr/0010-ecs-fargate.md)、[ADR-0011](../../docs/adr/0011-rds-postgresql-single-az.md)、[ADR-0015](../../docs/adr/0015-no-authentication.md)、[ADR-0017](../../docs/adr/0017-playwright-e2e-for-map-ui.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## アーキテクチャ

サーバー側で描画するモノリシックな Web アプリを、AWS 上のコンテナで動かす。

- Spring Boot が HTML（Thymeleaf）と、htmx で差し替える部分 HTML を返す。SPA にはしない
- 外部データはすべてサーバー側で取得し、PostgreSQL にキャッシュする。気象庁の潮位表は CORS に対応していないため、ブラウザから直接取得しない
- 機能は「釣り場データ」「外部条件データ」「判断支援」の3領域に分ける。各領域の中はヘキサゴナル（ports & adapters）で構成し、領域間は公開する入力 port（ユースケースの `interface`）だけで連携する。AWS の構成を性能やコストを見て変えても、ドメインとユースケースに波及しないようにするため（`architecture.md` を参照）
- 実行環境は ECS on Fargate（ALB の背後）、DB は RDS for PostgreSQL。アプリはステートレスにし、状態は DB にだけ持つ

## 主要技術

- **言語**: Java 25（LTS）
- **フレームワーク**: Spring Boot 4.x（Spring MVC、サーブレットスタック）
- **画面**: Thymeleaf + htmx。地図は Leaflet + OpenStreetMap タイル
- **データベース**: PostgreSQL（本番は Amazon RDS、ローカルは Docker）
- **ビルド**: Gradle（Kotlin DSL、Gradle Wrapper を同梱する）
- **確定した主な版**: Java 25、Spring Boot 4.1.x（Spring Modulith 2.1.x と組み合わせる。Boot 4.2 へは Modulith 2.2 の GA を確かめてから上げる）、htmx 2.0.x、Leaflet 1.9.4（htmx と Leaflet は WebJars で配る）、PostgreSQL 17

## 主なライブラリ

- **Spring Data JPA**: 永続化。エンティティは各領域の内側に閉じる
- **Flyway**: スキーマのマイグレーション。スキーマは SQL で管理し、JPA の自動生成（`ddl-auto`）は使わない
- **Spring の `RestClient`**: 外部 API（Open-Meteo、気象庁）の取得。テストではモックに差し替える
- **Spring Modulith**: 3領域の境界と依存の向きをテストで検証する
- **jMolecules + ArchUnit**: ヘキサゴナルの役割（port、adapter）を注釈で示し、依存の向きをテストで検証する（`architecture.md` を参照）
- **Bean Validation**: フォーム入力と設定値の検証
- **commons-suncalc 3.11**: 日の出・日の入りと月の位相（朔の時刻）の天文計算。外部ソースに頼らず算出し、月齢と潮回りの元にする（`conditions/domain` の `SunMoonCalculator` だけが使う）
- **java.time**: 日時はすべて `ZoneId.of("Asia/Tokyo")` を基準に扱う

## 開発の基準

### 型と null の扱い
- 領域の境界で受け渡すデータは `record` で表す。ORM のエンティティを領域の外へ渡さない
- 単位はフィールド名か型で明示する（例: `windSpeedMs`、`tideCm`、`directionDeg`）
- 欠損値は `null`（ボックス型）で表し、JSpecify の `@Nullable` で明示する。0 や番兵値（9999 など）を上位に漏らさない
- 区分値（釣り場の種別など）は `enum` にする

### コード品質
- Spotless でフォーマットを統一する。palantir-java-format、使っていない import の削除、ワイルドカード import の禁止、行末の空白の削除、ファイル末尾の改行（`*.gradle.kts` にも適用）
- スコア計算、潮回りの算出、固定長のパースなどのドメインロジックは、Spring に依存しない純粋なクラス・メソッドにし、I/O から分ける

### テスト
- JUnit 5 + AssertJ を使う
- DB を使うテストは Testcontainers の PostgreSQL で行う。H2 などの代替 DB は使わない
- 外部 API は必ずモックし、テストからネットワークに出ない
- 気象庁潮位表の固定長パースや潮回りの算出は、実データの断片をフィクスチャにして検証する
- 地図や htmx などブラウザでしか確かめられない動きは、Playwright for Java の E2E テストで検証する
  - 別のソースセット（`src/e2eTest/java`）とタスク（`./gradlew e2eTest`）に分け、件数は主要な利用者の流れだけに絞る。サーバー側の振る舞いは `@WebMvcTest` などの速いテストで確かめる
  - アプリは `@SpringBootTest`（ランダムポート）と Testcontainers の PostgreSQL で起動する
  - OSM のタイルなど外部への要求は Playwright で差し止める。htmx と Leaflet は WebJars で同じオリジンから配るので、テストからネットワークに出ない
  - 地図の状態は DOM の `data-*` 属性に反映し、それを確かめる（非同期の描画による不安定さを避ける）

## 開発環境

### 必要なツール
- JDK 25
- Docker（ローカルの PostgreSQL と Testcontainers に使う）
- Playwright のブラウザ（Chromium。E2E テストに使う。Playwright の CLI で取得する）

### よく使うコマンド
```bash
# 開発サーバー:   ./gradlew bootRun
# テスト:         ./gradlew test
# E2E テスト:     ./gradlew e2eTest（初回は playwrightInstall で Chromium を取得する）
# 構成図の生成:   ./gradlew architectureDocs
# フォーマット確認: ./gradlew spotlessCheck
# ビルド:         ./gradlew build
```

## 主な技術判断

- **Java + Spring Boot を選んだ理由**: roadmap の採用方針を参照。サーバー描画にすることで、画面も Java の中で完結させる
- **RDS for PostgreSQL を選んだ理由**: 少人数での常時稼働では Aurora Serverless v2 より安い。拡張が必要になれば Aurora に移行する
- **DB 接続の設定**: RDS の資格情報はコードや設定ファイルに書かず、実行環境（Secrets Manager など）から注入する。インフラの詳細は deployment の steering で決める
- **キャッシュ方針**: 外部 API の負荷とレート制限（Open-Meteo は約10,000回/日、600回/分）を避けるため、予報は 1〜3 時間、潮位表は年単位で DB にキャッシュする。ECS のタスクが複数になってもキャッシュを共有できるよう、アプリのメモリには持たない
- **データソースを混ぜない**: 潮位の主ソースは気象庁（潮位表基準面、cm）。Open-Meteo の `sea_level_height_msl` は基準面が異なるので、フォールバックとしてだけ使い、同じグラフには混ぜない
- **データの出どころを保持する**: Open-Meteo Marine が実際に返した格子点の座標と、釣り場からの距離を保持する。値は「沖合の状況」として扱う
- **出典表示は必須**: 以下を共通フッターなどで常に表示する
  - Open-Meteo（CC BY 4.0）
  - 気象庁（政府標準利用規約 2.0。「出典：気象庁ホームページ（潮位表）を加工して作成」）
  - © OpenStreetMap contributors
- **OSM タイル**: 通常の閲覧にだけ使う。一括の先読みやオフライン用の保存はしない
- **認証なし**: 信頼できる少人数での利用を前提とする

---
_依存ライブラリを網羅せず、開発パターンに影響する判断だけを記す_
