# エージェント型 SDLC と仕様駆動開発

エージェント型 SDLC 上で行う、Kiro 方式の仕様駆動開発（Spec-Driven Development）

## プロジェクトの前提

### パス
- Steering: `.kiro/steering/`
- Specs: `.kiro/specs/`

### Steering と Specification の違い

**Steering**（`.kiro/steering/`）- プロジェクト全体のルールと前提で AI を方向づける
**Specs**（`.kiro/specs/`）- 機能ごとの開発プロセスを形式化する

### 進行中の Specification
- 進行中の spec は `.kiro/specs/` で確認する
- 進捗は `/kiro-spec-status [feature-name]` で確認する

## 開発ガイドライン
- 思考は英語で行い、応答は日本語で生成する。プロジェクトのファイルに書く Markdown（requirements.md、design.md、tasks.md、research.md、検証レポートなど）は、すべてその spec に設定された言語（spec.json.language を参照）で書かなければならない。

## 最小ワークフロー
- フェーズ 0（任意）: `/kiro-steering`、`/kiro-steering-custom`
- Discovery: `/kiro-discovery "idea"` — 進め方を決め、複数 spec のプロジェクトでは brief.md と roadmap.md を作成する
- フェーズ 1（Specification）:
  - 単一の spec: `/kiro-spec-quick {feature} [--auto]`、または段階的に:
    - `/kiro-spec-init "description"`
    - `/kiro-spec-requirements {feature}`
    - `/kiro-validate-gap {feature}`（任意: 既存コードベースがある場合）
    - `/kiro-spec-design {feature} [-y]`
    - `/kiro-validate-design {feature}`（任意: 設計レビュー）
    - `/kiro-spec-tasks {feature} [-y]`
  - 複数の spec: `/kiro-spec-batch` — roadmap.md のすべての spec を、依存関係の段階ごとに並列で作成する
- フェーズ 2（実装）: `/kiro-impl {feature} [tasks] [--review required|inline|off]`
  - タスク番号なし: 自律モード（タスクごとのサブエージェント + 独立したレビュー + 最終検証）
  - タスク番号あり: 手動モード（選んだタスクをメインのコンテキストで実行し、完了前にはやはりレビューを通す）
  - `--review off` はタスク単位のレビューを省く。意図して使い、最終の品質ゲートとして `/kiro-validate-impl {feature}` は必ず残す
  - `/kiro-validate-impl {feature}`（単独での再検証）
- 進捗確認: `/kiro-spec-status {feature}`（いつでも使える）

## スキルの構成
スキルは `.claude/skills/kiro-*/SKILL.md` にある
- 各スキルは `SKILL.md` を持つディレクトリ
- スキルは会話のコンテキストを参照しながらインラインで実行される
- 効率のため、スキルは並列の調査をサブエージェントに任せることがある
- スキルのディレクトリには追加のファイル（テンプレート、例）を置ける
- `kiro-review` — レビュー担当のサブエージェントが使う、タスク単位の批判的レビューの手順
- `kiro-debug` — デバッグ担当のサブエージェントが使う、根本原因優先のデバッグ手順
- `kiro-verify-completion` — 成功や完了を主張する前に、新しい証拠で確認するためのゲート
- ユーザーが明示的に求めたスキルと、タスクの領域（設計、アクセシビリティ、UX を含む）に関係するスキルを使う。
- まず説明やメタデータからスキルを選び、選んだスキルとタスクに必要な参考資料だけを読む。
- ホストとプロジェクトの明示的なルールに従い、必須のワークフローのチェックは省かない。タスクが小さいという理由だけで関係するスキルを飛ばさない。

## 開発ルール
- 3 フェーズの承認ワークフロー: 要件 → 設計 → タスク → 実装
- 各フェーズで人間のレビューが必要。`-y` は意図して早送りするときだけ使う
- steering を最新に保ち、`/kiro-spec-status` で整合を確認する
- steering は AI 向けの規約として簡潔に保つ。人間の合意形成や設計理解のためのドキュメント（説明、図、背景、比較）は `docs/` に書き、steering からはリンクで参照する（`docs/README.md`）
- ユーザーの指示に正確に従い、その範囲内では自律的に動く。必要なコンテキストを集め、依頼された作業をこの実行の中で最後までやり遂げる。質問するのは、欠かせない情報が足りないときか、指示が致命的にあいまいなときだけにする。

## Steering の設定
- spec と実装の作業では、`.kiro/steering/` から下記の基本 steering ファイルを読み込む。変更のないファイルは読み直さず、今のコンテキストにあるものを使う。
- 追加の steering は、プロジェクトのルールで必要なときかタスクに関係するときだけ読み込む。
- 既定のファイル: `product.md`、`tech.md`、`structure.md`
- カスタムファイルも使える（`/kiro-steering-custom` で管理する）
