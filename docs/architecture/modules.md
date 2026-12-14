# モジュール構成図

規約の正本は `.kiro/steering/architecture.md`。ここでは図で全体を示す。

> **コードから生成した図**: 実装に基づくモジュール間の依存の図と、モジュールごとの Canvas は [`generated/`](generated/) にある（Spring Modulith の `Documenter` で生成、[ADR-0018](../adr/0018-architecture-docs-as-code-modulith-documenter.md)）。実態はそちらが正しい。このページの図は、考え方を説明するための手書きの図として残す。
>
> - 生成し直すには `./gradlew architectureDocs` を実行する（`generated/` は手で編集しない）
> - 全モジュールの依存: [`components.svg`](generated/components.svg)
> - モジュールごと: `core`（[図](generated/module-core.svg)・[Canvas](generated/module-core.adoc)）、`spots`（[図](generated/module-spots.svg)・[Canvas](generated/module-spots.adoc)）
>
> ![コードから生成した全モジュールの依存の図](generated/components.svg)

## モジュール間の依存

矢印は「依存する」向き。他モジュールに依存してよいのは、パッケージ直下の公開 API（入力 port、受け渡し用の `record`・列挙）だけ。

```mermaid
flowchart TB
  comparison["comparison<br/>判断支援（比較・採点・表示）<br/>spec: spot-comparison"]
  spots["spots<br/>釣り場データ（ユーザー入力）<br/>spec: spot-registry"]
  conditions["conditions<br/>外部条件データ（取得・正規化・キャッシュ）<br/>spec: marine-conditions"]
  core["core<br/>共通の値、共通レイアウト、出典フッター<br/>spec: spot-registry が用意"]

  comparison -->|"公開 API のみ"| spots
  comparison -->|"公開 API のみ"| conditions
  comparison --> core
  spots --> core
  conditions --> core
```

- `spots` と `conditions` は互いに依存しない。座標と観測地点コードは `comparison` が引数で受け渡す
- 逆向きの依存（`spots` / `conditions` → `comparison`、`core` → 機能モジュール）は持たない

## モジュール内のレイヤー（ヘキサゴナル）

実線は「呼ぶ・依存する」、点線は「実装する」。中心（`domain`、`application`）は素の Java で、Spring・JPA・AWS SDK に依存しない。

```mermaid
flowchart LR
  subgraph outside_in["外側（入力）"]
    web["adapter/in/web<br/>…Controller<br/>Spring MVC、Thymeleaf、htmx"]
    future_in["adapter/in/batch、lambda など<br/>（将来）"]
  end

  subgraph center["中心（素の Java）"]
    inport["入力 port<br/>…UseCase<br/>（パッケージ直下 = 公開 API）"]
    svc["application<br/>…Service"]
    domain["domain<br/>エンティティ、値オブジェクト<br/>パース・算出・採点"]
    outport["出力 port<br/>（application に定義）"]
  end

  subgraph outside_out["外側（出力）"]
    persist["adapter/out/persistence<br/>JPA、…JpaEntity"]
    ext["adapter/out/external<br/>RestClient、…Client"]
    other["adapter/out/〈他モジュール名〉<br/>他モジュールの入力 port を呼ぶ"]
  end

  config["config<br/>Bean の組み立て<br/>@ConfigurationProperties"]

  web --> inport
  future_in --> inport
  svc -.->|実装| inport
  svc --> domain
  svc --> outport
  persist -.->|実装| outport
  ext -.->|実装| outport
  other -.->|実装| outport
  config -.->|組み立て| svc
  config -.->|組み立て| persist
  config -.->|組み立て| ext
```

## 他モジュールの呼び出し方（例: comparison → spots）

`comparison` のユースケースは `spots` の型を知らない。自分の出力 port を通し、出力アダプタが `spots` の入力 port を呼ぶ。

```mermaid
flowchart LR
  subgraph comparison
    cs["CompareSpotsService<br/>application"]
    src["SpotSource<br/>出力 port"]
    ad["SpotSourceAdapter<br/>adapter/out/spots"]
    cs --> src
    ad -.->|実装| src
  end
  subgraph spots
    uc["FindSpotsUseCase<br/>入力 port（公開 API）"]
    fs["FindSpotsService<br/>application"]
    fs -.->|実装| uc
  end
  ad --> uc
```

将来 `spots` を別のサービスに切り出すときは、`SpotSourceAdapter` を HTTP 呼び出しに差し替えるだけで済む。

## 規約の検査

| 規約 | 検査 |
|---|---|
| モジュール間の依存と公開 API | Spring Modulith の `ApplicationModules.verify()` |
| ヘキサゴナルの依存の向き | jMolecules の注釈 + ArchUnit の `ensureHexagonal()` |
| 中心が素の Java であること | ArchUnit |
| 他モジュールの型を使う場所 | ArchUnit（`adapter/out/〈他モジュール名〉` だけに許可） |

## 関連

- [ADR-0004](../adr/0004-feature-modules-hexagonal.md)、[ADR-0005](../adr/0005-three-domains-one-way-dependency.md)
