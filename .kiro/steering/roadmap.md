# ロードマップ

> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0002](../../docs/adr/0002-server-side-rendering.md)、[ADR-0003](../../docs/adr/0003-java-spring-boot.md)、[ADR-0005](../../docs/adr/0005-three-domains-one-way-dependency.md)、[ADR-0010](../../docs/adr/0010-ecs-fargate.md)、[ADR-0011](../../docs/adr/0011-rds-postgresql-single-az.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## 概要
数日後（1〜3日先）の海釣り（堤防・磯・サーフ）の釣り場選びを支援する、自分と仲間向けのPC Webアプリ。現状は天気・風・波を複数サイトで見比べ、潮回り・時合いを別途調べる手間がかかっている。自分で登録した候補釣り場について、風・波・天気・潮汐・日の出入りを1画面に集約し、候補地×日時の比較一覧と参考スコアを表示する。

## 採用方針
- **採用**: Java + Spring Boot のサーバー描画アプリを AWS 上で動かす
  - 言語・フレームワーク: Java 25（LTS）、Spring Boot 4.x、ビルドは Gradle（Kotlin DSL）
  - 画面: Thymeleaf + htmx。地図は Leaflet + OpenStreetMap タイル
  - データベース: Amazon RDS for PostgreSQL（db.t4g.micro、シングル AZ）。釣り場データと、予報・潮位表のキャッシュを保存する
  - 実行環境: Amazon ECS on Fargate + 内部 ALB。公開は CloudFront の既定ドメイン（HTTPS）で行う
- **理由**:
  - 気象庁潮位表は CORS に対応していないため、サーバー側で取得する必要がある
  - 釣り場データを仲間と共有するため、サーバー側に保存する必要がある
  - SPA にせずサーバー描画にすることで、Java だけで完結させる
- **不採用の案**:
  - Aurora Serverless v2 — 最小 0 ACU では一時停止からの再開に 15 秒前後かかり、最小 0.5 ACU では RDS（db.t4g.micro）の約 3 倍のコストになるため不採用。拡張が必要になれば、RDS から Aurora へ移行する
  - App Runner / EC2 1台 / Lambda + SnapStart — 運用の標準性と将来の拡張性から ECS Fargate を選んだ
  - Maven — Spring Initializr の既定である Gradle を選んだ

## 範囲
- **対象**: 釣り場の登録・編集（地図で位置指定、向き・種別）、1〜3日先の風・波・天気・潮汐・日の出入りの取得とキャッシュ、候補地×日時の比較一覧、条件ベースの参考スコア、データ出典表示
- **対象外**: 釣果情報（記録・外部収集とも）、釣り場の自動列挙、ユーザーアカウント・認証、スマホ最適化・ネイティブアプリ、4日以上先の予報、通知

## 制約
- 個人・少人数の非商用利用（Open-Meteo 無料枠は非商用のみ。約10,000回/日・600回/分）
- 出典表示が必須:
  - Open-Meteo（CC BY 4.0）: 「Weather data by Open-Meteo.com」＋リンク
  - 気象庁（政府標準利用規約 2.0）: 「出典：気象庁ホームページ（潮位表）を加工して作成」
  - OpenStreetMap: 「© OpenStreetMap contributors」。タイルの一括先読み・オフライン利用は禁止
- 外部APIへの負荷を抑えるため、予報は1〜3時間、潮位表は年単位でキャッシュする
- 対象地域は日本沿岸。時刻はすべて Asia/Tokyo で扱う

## 境界の方針
- **この分け方の理由**: 「釣り場データ（ユーザー入力）」「外部条件データ（取得・正規化・キャッシュ）」「判断支援（比較・採点・表示）」は変更理由がそれぞれ異なる。登録と条件取得はドメインとしては互いに依存せず（条件取得が依存するのは spot-registry が用意する core 基盤のみ）、ほぼ並行して実装でき、比較画面は両者の公開インターフェースだけを使う。
- **注意すべき境界**:
  - spot-registry → marine-conditions: 釣り場の座標と、任意で指定する潮位観測地点コードの受け渡し
  - marine-conditions → spot-comparison: 時間別の条件データのスキーマ（単位、欠損値、Open-Meteo が実際に返した格子点、潮位の基準面）
  - 釣り場の「向き（海側の方位）」は spot-registry が持ち、spot-comparison が風向きとの関係の採点に使う

<!-- 次の見出しと各行の "Dependencies:" は /kiro-spec-batch が読み取るため英語のまま残す -->
## Specs (dependency order)
- [x] spot-registry -- 候補釣り場の登録・編集・削除（地図で位置指定、種別、海側の方位、メモ）。Dependencies: none
- [x] marine-conditions -- 座標と期間を指定して、時間別の風・波・天気・潮汐・日の出入り・潮回りを取得・正規化・キャッシュする。Dependencies: spot-registry（core 基盤のみ。純粋ロジック・パーサ・クライアントは並行実装可）
- [ ] spot-comparison -- 候補地×日時の比較一覧と参考スコアの表示。Dependencies: spot-registry, marine-conditions
