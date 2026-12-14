# ADR-0003: Java + Spring Boot を採用する

- **ステータス**: 採用（実装前）
- **日付**: 2026-12-12
- **関係する steering**: `tech.md` の「主要技術」「主な技術判断」、`roadmap.md` の「採用方針」

## 背景

- 本プロジェクトは会社の基幹システム開発の予行練習を兼ねる（`architecture.md` の「この方式を選んだ理由」）
- サーバー側での取得と保存が必要になる（[ADR-0002](0002-server-side-rendering.md)）
- 一度別の言語で実装を進めたが、言語選定前の状態に戻して選び直した（コミット `fb31345`）

## 決定

- 言語は Java 25（LTS）、フレームワークは Spring Boot 4.x（Spring MVC、サーブレットスタック）
- ビルドは Gradle（Kotlin DSL）。Gradle Wrapper を同梱する

## 検討した選択肢

| 選択肢 | 良い点 | 悪い点 | 判断 |
|---|---|---|---|
| Java + Spring Boot（採用） | | | 採用 |
| Gradle（採用） | Spring Initializr の既定 | | 採用 |
| Maven | | | 不採用: Spring Initializr の既定である Gradle を選んだ |

> **要補記**: 言語・フレームワークの比較対象と、選んだ理由。steering には「roadmap の採用方針を参照」としか書かれておらず、roadmap の理由はサーバー側で処理する必要性（言語を問わない）にとどまる。基幹システムで想定する言語との一致など、実際の理由を書く。
>
> **要補記**: 最初に別の言語で実装し、選び直した経緯。

## 結果

### 良い点

### 受け入れたトレードオフ

> **要補記**

## 見直す条件

> **要補記**

## 関連

- [ADR-0004](0004-feature-modules-hexagonal.md)
