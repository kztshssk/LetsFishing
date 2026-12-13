# 設計ドキュメント

人間が読むための設計ドキュメント。AI 向けのルールと前提は `.kiro/steering/`、機能ごとの要件と設計は `.kiro/specs/` にある。

## steering との関係

- **決定の正本は ADR とする**。なぜそう決めたか、何と比べたか、いつ見直すかを残す
- steering は ADR などの決定を、AI が毎回読む規約として要約したもの。決定を変えるときは、先に ADR を書き（または置き換え）、その後 steering に反映する
- 初版（2026-12-13）は、2026-12-12 時点の steering から起こした。steering に記録がなく、人間が補う必要がある箇所は **要補記** と示している

## 構成

| 置き場所 | 内容 |
|---|---|
| [`architecture/`](architecture/README.md) | 全体を見渡す図（コンテキスト、モジュール、AWS、デプロイ、エラー処理） |
| [`adr/`](adr/README.md) | 設計判断の記録（Architecture Decision Record） |

## 初めて読む人の順番

1. `.kiro/steering/product.md` — 何のためのアプリか
2. [システムコンテキスト図](architecture/context.md) — 誰が使い、何とつながるか
3. [モジュール構成図](architecture/modules.md) — コードの分け方と依存の向き
4. [AWS 構成図](architecture/aws.md) — どこで動くか
5. [ADR の一覧](adr/README.md) — 気になる判断の理由
