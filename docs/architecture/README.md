# アーキテクチャの図

全体を見渡すための図。図はすべて Mermaid で書き、差分を追えるようにする。初版は 2026-12-12 時点の steering から起こした（実装前の方針）。

| 図 | 示すもの | 元にした steering |
|---|---|---|
| [システムコンテキスト](context.md) | 利用者、アプリ、外部システムの関係 | product.md、tech.md |
| [モジュール構成](modules.md) | モジュール間の依存、モジュール内のレイヤー、他モジュールの呼び出し方 | architecture.md、structure.md |
| [AWS 構成](aws.md) | AWS 上の配置と通信の向き | deployment.md |
| [デプロイの流れ](deployment.md) | CI/CD、ローリング更新、マイグレーションの順序 | deployment.md |
| [エラー処理の流れ](error-handling.md) | 失敗の分類と、層ごとの変換 | error-handling.md |
| [生成した図（`generated/`）](generated/) | 実装から生成したモジュール間の依存の図と、モジュールごとの Canvas | コード（Spring Modulith の `Documenter`、ADR-0018） |
| [データモデル（ER 図）](data-model.md) | モジュールごとのテーブルと、テーブルどうしの関係 | architecture.md、spot-registry と marine-conditions の design、V1〜V3 のマイグレーション |
| [条件データの形式](conditions-data-format.md) | conditions が返す条件データの読み方（形式の版、単位、値なし、取得状態、潮位の基準面、月齢と潮回りの対応表） | marine-conditions の design と research、conditions の公開 API |

## まだない図

| 図 | 作る時期 |
|---|---|
| 比較画面の表示までのシーケンス図 | spot-comparison の design ができたとき |
| ER 図の comparison の部分 | spot-comparison の design ができたとき（spots と conditions の部分は作成済み） |
| AWS 構成図（公式アイコン版、draw.io） | インフラのコードを書き始めるとき。aws-architecture-diagram スキルで作れる |

## 更新の決まり

- steering や ADR を変えたら、関係する図も同じ変更で直す
- 実装が始まったら、方針ではなく実態に合わせる
- `generated/` の中は手で編集しない。`./gradlew architectureDocs` で生成し直す（CI で差分がないことを確かめる）
