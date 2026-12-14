# ADR（設計判断の記録）

1 つの判断を 1 ファイルに書く。書式は [template.md](template.md) に従う。

## 運用

- 番号は通し番号にし、振り直さない
- 承認済みの ADR の「決定」は書き換えない。判断を変えるときは新しい ADR を書き、古い ADR のステータスを「置き換え済み（ADR-xxxx）」にする
- 誤字や、**要補記** の箇所を埋める変更は、そのまま直してよい
- 決定を変えたら、関係する steering を同期する

## ステータス

| ステータス | 意味 |
|---|---|
| 提案 | 検討中 |
| 採用（実装前） | 方針として決めたが、まだコードで確かめていない |
| 採用 | 実装で確かめた |
| 置き換え済み | 新しい ADR に置き換えられた |
| 廃止 | 取りやめた |

## 一覧

| 番号 | 判断 | ステータス | 主な steering |
|---|---|---|---|
| [0001](0001-record-decisions-in-adr.md) | 設計判断を ADR で記録する | 採用 | – |
| [0002](0002-server-side-rendering.md) | サーバー描画の Web アプリにする（SPA にしない） | 採用（実装前） | tech.md |
| [0003](0003-java-spring-boot.md) | Java + Spring Boot を採用する | 採用（実装前） | tech.md、roadmap.md |
| [0004](0004-feature-modules-hexagonal.md) | 機能モジュール × ヘキサゴナルアーキテクチャにする | 採用（実装前） | architecture.md |
| [0005](0005-three-domains-one-way-dependency.md) | 3 つの機能領域に分け、依存を一方向にする | 採用（実装前） | architecture.md、structure.md |
| [0006](0006-server-side-fetch-and-db-cache.md) | 外部データをサーバー側で取得し、DB にキャッシュする | 採用（実装前） | tech.md |
| [0007](0007-tide-source-separation.md) | 潮位は気象庁を主ソースにし、Open-Meteo と混ぜない | 採用（実装前） | tech.md |
| [0008](0008-external-failures-as-values.md) | 外部ソースの障害を例外ではなく値で返す | 採用（実装前） | error-handling.md |
| [0009](0009-no-retry-in-request.md) | 要求の中ではリトライしない | 採用（実装前） | error-handling.md |
| [0010](0010-ecs-fargate.md) | 実行環境に ECS on Fargate を使う | 採用（実装前） | tech.md、roadmap.md |
| [0011](0011-rds-postgresql-single-az.md) | DB に RDS for PostgreSQL（シングル AZ）を使う | 採用（実装前） | tech.md、roadmap.md、deployment.md |
| [0012](0012-no-nat-gateway.md) | NAT ゲートウェイを使わず、タスクにパブリック IP を付ける | 採用（実装前） | deployment.md |
| [0013](0013-cloudfront-default-domain-vpc-origin.md) | CloudFront の既定ドメインと VPC オリジンで公開する | 採用（実装前） | deployment.md |
| [0014](0014-no-staging-environment.md) | 検証環境を置かない | 採用（実装前） | deployment.md |
| [0015](0015-no-authentication.md) | 認証を設けない | 採用（実装前） | tech.md、product.md |
| [0016](0016-flyway-backward-compatible-migration.md) | Flyway を起動時に実行し、マイグレーションを後方互換にする | 採用（実装前） | deployment.md |
| [0017](0017-playwright-e2e-for-map-ui.md) | 地図の操作を Playwright for Java の E2E テストで検証する | 採用（実装前） | tech.md、deployment.md |
| [0018](0018-architecture-docs-as-code-modulith-documenter.md) | モジュール構成の図を Spring Modulith の Documenter でコードから生成する | 採用（実装前） | architecture.md、deployment.md |
