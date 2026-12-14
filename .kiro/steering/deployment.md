# デプロイの方針

[目的: 少人数向けのアプリを、低コストで、同じ手順を繰り返せる形で AWS に出す]

> 新規プロジェクトのため、ここに書くのは採用予定の方針。インフラのコードを書き始めたら実態と同期する。
> 判断の理由・比較した案・見直す条件は ADR を正本とする（[ADR-0010](../../docs/adr/0010-ecs-fargate.md)、[ADR-0011](../../docs/adr/0011-rds-postgresql-single-az.md)、[ADR-0012](../../docs/adr/0012-no-nat-gateway.md)、[ADR-0013](../../docs/adr/0013-cloudfront-default-domain-vpc-origin.md)、[ADR-0014](../../docs/adr/0014-no-staging-environment.md)、[ADR-0016](../../docs/adr/0016-flyway-backward-compatible-migration.md)、[ADR-0017](../../docs/adr/0017-playwright-e2e-for-map-ui.md)、[ADR-0018](../../docs/adr/0018-architecture-docs-as-code-modulith-documenter.md)）。判断を変えるときは、先に ADR を書いてからこのファイルを同期する。

## 基本の考え方

- インフラはすべて AWS CDK（Java）で定義する。コンソールでの手作業の変更はしない
- デプロイは GitHub Actions で自動化する。テストが通らなければデプロイしない
- 利用者は少人数なので、冗長化よりコストの低さを優先する。ただし釣り場データは失わないようにする
- 予報・潮位表のキャッシュは作り直せるデータ、釣り場データは失ってはいけないデータとして区別する

## 環境

| 環境 | 場所 | 用途 |
|---|---|---|
| ローカル | 開発者の PC | 開発とテスト。PostgreSQL は Docker で動かす |
| 本番 | AWS 東京リージョン（ap-northeast-1） | 仲間が使う唯一の環境 |

- 検証環境は置かない。本番に出す前の確認は、ローカルと CI のテスト（Testcontainers を含む）で行う
- Spring のプロファイルは `local` と `prod` の2つにする。環境ごとの違いは環境変数とプロファイルで吸収し、コードの分岐は作らない

## 構成

```
利用者 → CloudFront（既定ドメイン xxxx.cloudfront.net、HTTPS）
       → VPC オリジン → 内部 ALB（HTTP）
       → ECS on Fargate（Spring Boot、ARM64）→ RDS for PostgreSQL
```

- **ネットワーク**: VPC は 2 つの AZ にまたがる（ALB の要件）。内部 ALB と RDS は外部に出られないサブネット、Fargate のタスクはパブリックサブネットに置く
  - NAT ゲートウェイと VPC エンドポイントは月額の固定費が大きいので使わない。その代わり、Fargate のタスクにパブリック IP を付け、外部 API と ECR へ直接接続する
  - インターネットから直接届く入口は CloudFront だけにする。ALB は CloudFront の VPC オリジンからだけ、タスクは ALB からだけ、RDS はタスクからだけ通信を受け付ける
- **ECS**: 常時 1 タスク（0.25 vCPU / 1 GB から始め、起動が遅ければ上げる）。Graviton（ARM64）でコストを抑える
- **RDS**: db.t4g.micro、シングル AZ。削除保護を有効にする
- **HTTPS とドメイン**: 独自ドメインは取得せず、CloudFront の既定ドメインと既定の証明書で HTTPS にする。HTTP は CloudFront で HTTPS へリダイレクトする。CloudFront から ALB までは AWS の内部ネットワークを HTTP で通す
  - 独自ドメインが必要になったら、Route 53 と ACM（us-east-1 で発行）を追加して CloudFront に付ける。アプリ側の変更は不要にしておく
- **CloudFront のキャッシュ**: HTML と htmx の部分 HTML は利用者ごとの状態を含みうるので、キャッシュしない。全ヘッダー（`HX-Request` などの htmx のヘッダーを含む）、クエリ、Cookie をオリジンへ転送し、POST などすべてのメソッドを通す。静的ファイル（`/css`、`/js` など）だけをキャッシュしてよい
- **URL の生成**: アプリが受け取る Host は ALB の内部名になるので、アプリは絶対 URL を生成しない。リダイレクトは相対 URL にする（Tomcat の `use-relative-redirects` を有効にする）

## リポジトリ上の置き場所

- **インフラのコード**: `infra/` に CDK アプリを置く。アプリ本体とは別の Gradle プロジェクトにする
- **ワークフロー**: `.github/workflows/` に置く

## CI/CD の流れ

```
プルリクエスト: テスト（./gradlew build）→ E2E テスト（./gradlew e2eTest）→ CDK の差分確認（cdk diff）
main へのマージ: テスト → イメージのビルド → ECR へ push → cdk deploy → 稼働確認
```

- **E2E テスト**: プルリクエストのたびに実行し、失敗したらマージしない。ランナーには Docker（Testcontainers）と Playwright のブラウザ（Chromium）が必要。ブラウザは Playwright の CLI で取得し、時間を短くするためにキャッシュする（ADR-0017）
- **アーキテクチャの図**: プルリクエストのたびに `./gradlew architectureDocs` で生成し直し、`docs/architecture/generated/` に差分が出たら失敗にする（ADR-0018）

- **AWS への認証**: GitHub Actions から OIDC で IAM ロールを引き受ける。アクセスキーは発行しない。ロールの権限はデプロイに必要な範囲に絞る
- **イメージ**: `./gradlew bootBuildImage` で ARM64 のイメージを作る。タグは Git のコミット SHA にし、ECR ではタグの上書きを禁止する
- **本番の承認**: GitHub の Environment（`production`）に保護ルールを付け、必要なら手動承認を挟めるようにする
- **再現性**: Gradle Wrapper と依存のバージョンを固定する。GitHub Actions のアクションもバージョンを固定する

## 無停止デプロイとマイグレーション

- **ローリング更新**: 最小稼働率 100%、最大 200% にし、新しいタスクが正常になってから古いタスクを止める。タスクが 1 つでも停止しない
- **ヘルスチェック**: Spring Boot Actuator の `/actuator/health/readiness` を ALB のヘルスチェックに使う。起動に時間がかかるので、ヘルスチェックの猶予期間を設ける
- **終了処理**: `server.shutdown=graceful` で処理中のリクエストを終えてから止める。ALB の登録解除の待ち時間は短めにする
- **マイグレーション**: Flyway はアプリの起動時に実行する。更新中は新旧のタスクが同時に動くので、スキーマの変更は旧バージョンでも動く形にする（列の追加 → コードの切り替え → 古い列の削除、の順に分ける）

## ロールバック

- ECS のデプロイのサーキットブレーカーを有効にし、新しいタスクが起動しなければ自動で前のバージョンに戻す
- 手動で戻すときは、前のコミット SHA のイメージを指定してデプロイを再実行する（`workflow_dispatch` で実行できるようにする）
- DB のマイグレーションは戻さず、修正のマイグレーションを追加して前に進める

## 設定と秘密情報

- 設定は環境変数で渡す。秘密情報をリポジトリ、イメージ、CDK のコードに書かない
- RDS のパスワードは RDS が管理するシークレット（Secrets Manager）に置き、ECS のタスク定義の `secrets` で注入する
- 必須の設定値は `@ConfigurationProperties` の検証で起動時に確かめ、足りなければ起動を失敗させる

## 監視

- **ログ**: 標準出力に構造化ログ（JSON）で出し、CloudWatch Logs に集める。保存期間は 30 日程度にする
- **アラーム**: 次の条件で SNS からメールで通知する
  - ALB の 5xx エラーの増加
  - 正常なタスクが 0 になったとき
  - RDS の空きストレージの減少
- **コスト**: AWS Budgets で月額の予算を設定し、超えそうになったら通知する

## バックアップと復旧

- RDS の自動バックアップを 7 日間保持する。CDK でスタックを削除したときもスナップショットを残す
- シングル AZ なので、障害時はスナップショットから復元する（数十分の停止を許容する）
- キャッシュのテーブルは復元できなくてもよい。復旧後に外部 API から取り直す

---
_クラウドの操作手順ではなく、デプロイの型と安全策を記す_
