# デプロイの流れ

規約の正本は `.kiro/steering/deployment.md`。検証環境は置かず、ローカル → 本番の 2 段にする（[ADR-0014](../adr/0014-no-staging-environment.md)）。

## CI/CD

```mermaid
flowchart TB
  subgraph pr["プルリクエスト"]
    pr1["テスト<br/>./gradlew build（Testcontainers を含む）"] --> pr3["E2E テスト<br/>./gradlew e2eTest（Playwright）"]
    pr3 --> pr2["CDK の差分確認<br/>cdk diff"]
  end

  subgraph main["main へのマージ"]
    m1["テスト"] --> m2["イメージのビルド<br/>bootBuildImage、ARM64"]
    m2 --> m3["ECR へ push<br/>タグ = コミット SHA、上書き禁止"]
    m3 --> approve{"production の保護ルール<br/>（必要なら手動承認）"}
    approve --> m4["cdk deploy"]
    m4 --> m5["稼働確認"]
  end

  pr --> main
```

- GitHub Actions から AWS へは OIDC で IAM ロールを引き受ける。アクセスキーは発行しない
- E2E テストはプルリクエストのたびに実行し、失敗したらマージしない（[ADR-0017](../adr/0017-playwright-e2e-for-map-ui.md)）
- 手動で戻すときは、前のコミット SHA を指定して `workflow_dispatch` で再実行する

## ローリング更新

最小稼働率 100%、最大 200%。新しいタスクが正常になってから古いタスクを止めるので、タスクが 1 つでも停止しない。

```mermaid
sequenceDiagram
  participant ECS
  participant New as 新しいタスク
  participant ALB
  participant Old as 古いタスク

  ECS->>New: 起動
  New->>New: Flyway のマイグレーション
  ALB->>New: ヘルスチェック（/actuator/health/readiness）
  alt 正常
    ALB->>ALB: 新しいタスクを登録
    ALB->>Old: 登録解除（待ち時間は短め）
    Old->>Old: 処理中の要求を終えて停止（graceful）
  else 起動しない
    ECS->>ECS: サーキットブレーカーで前のバージョンに戻す
  end
```

## マイグレーションの順序

更新中は新旧のタスクが同時に動くので、スキーマの変更は旧バージョンでも動く形にする（[ADR-0016](../adr/0016-flyway-backward-compatible-migration.md)）。例: 列の名前を変える場合。

```mermaid
flowchart LR
  r1["リリース 1<br/>新しい列を追加<br/>（旧コードはそのまま動く）"] --> r2["リリース 2<br/>コードを新しい列に切り替え"] --> r3["リリース 3<br/>古い列を削除"]
```

- マイグレーションは戻さず、修正のマイグレーションを追加して前に進める
