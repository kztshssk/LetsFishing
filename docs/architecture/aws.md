# AWS 構成図

規約の正本は `.kiro/steering/deployment.md`。東京リージョン（ap-northeast-1）の本番環境だけを示す。インフラはすべて AWS CDK（Java）で定義する。

> 公式アイコンを使った版（draw.io）は、インフラのコードを書き始めるときに作る。

## 配置と通信

```mermaid
flowchart LR
  user["利用者のブラウザ"]
  cf["CloudFront<br/>既定ドメイン、HTTPS<br/>静的ファイルだけキャッシュ"]

  subgraph vpc["VPC（2 つの AZ）"]
    subgraph isolated["外部に出られないサブネット"]
      alb["内部 ALB"]
      rds[("RDS for PostgreSQL<br/>db.t4g.micro、シングル AZ<br/>削除保護、自動バックアップ 7 日")]
    end
    subgraph public["パブリックサブネット"]
      task["ECS on Fargate<br/>Spring Boot、ARM64<br/>常時 1 タスク、パブリック IP"]
    end
  end

  ecr["ECR"]
  sm["Secrets Manager<br/>RDS のパスワード"]
  logs["CloudWatch Logs<br/>構造化ログ、30 日"]
  alarm["CloudWatch アラーム → SNS → メール"]
  ext["Open-Meteo、気象庁"]

  user -->|HTTPS| cf
  cf -->|"VPC オリジン（HTTP）"| alb
  alb -->|HTTP| task
  task --> rds
  task -->|"パブリック IP 経由"| ext
  task -->|"イメージの取得"| ecr
  task -->|"起動時に注入"| sm
  task --> logs
  logs -.-> alarm
```

## 通信の制限

インターネットから直接届く入口は CloudFront だけ。

| 受け付ける側 | 受け付ける相手 |
|---|---|
| 内部 ALB | CloudFront の VPC オリジンだけ |
| Fargate のタスク | ALB だけ |
| RDS | タスクだけ |

- NAT ゲートウェイと VPC エンドポイントは使わない。タスクはパブリック IP で外部 API、ECR、Secrets Manager へ直接接続する（[ADR-0012](../adr/0012-no-nat-gateway.md)）

## 監視

| 対象 | 通知の条件 |
|---|---|
| ALB | 5xx エラーの増加 |
| ECS | 正常なタスクが 0 |
| RDS | 空きストレージの減少 |
| 費用 | AWS Budgets の月額予算を超えそう |

## 関連

- [ADR-0010](../adr/0010-ecs-fargate.md)、[ADR-0011](../adr/0011-rds-postgresql-single-az.md)、[ADR-0012](../adr/0012-no-nat-gateway.md)、[ADR-0013](../adr/0013-cloudfront-default-domain-vpc-origin.md)
- [デプロイの流れ](deployment.md)
