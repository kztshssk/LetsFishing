# Architecture & Layer Conventions

> 各 spec の design に散らばっているレイヤー規約を、プロジェクト共通のルールとしてまとめたもの。新しい機能パッケージやモジュールを追加するときは、ここを正本とする。
> 機能領域の分け方は `structure.md`、技術選定は `tech.md` を参照。

## Architectural Style

**機能パッケージ（feature-first）＋ 薄いレイヤー ＋ 純粋なコアと I/O の殻**

- 機能ごとに `app/<feature>/` に分け、その中をレイヤーに分ける
- ドメインの判断（採点、潮回りの算出、パース、組み立て）は I/O のない純粋関数にする。I/O（DB、HTTP、ファイル）は外側の薄い層に寄せる
- ヘキサゴナル（ports & adapters）は採用しない。理由は、CRUD が中心で、外部ソースもそれぞれ 1 実装しかなく、抽象を増やす負担が利点を上回るため。抽象インターフェース（`Protocol`）は、テストで差し替える必要がある境界にだけ置く（例: `comparison` の `ConditionsProvider`）
- テストのしやすさは、ポートではなく次の 3 つで確保する: FastAPI の `dependency_overrides`、起動フックでの注入、respx

## Package Dependency Rules

```
app.main ──► 各 feature.py（main だけが import する）
comparison ──► spots（公開モジュールのみ）
comparison ──► conditions（公開モジュールのみ）
spots / conditions / comparison ──► core
```

| from \ to | core | spots | conditions | comparison |
|---|---|---|---|---|
| core | – | ✗ | ✗ | ✗ |
| spots | ✓ | – | ✗ | ✗ |
| conditions | ✓ | ✗ | – | ✗ |
| comparison | ✓ | 公開のみ | 公開のみ | – |

- `core` は機能パッケージを import しない。例外は composition root の `app/main.py` だけ
- `spots` ⇄ `conditions` の相互依存は持たない。両者をつなぐデータ（座標、観測地点コード）は、`comparison` が引数で受け渡す
- 逆向きの依存（上流 → `comparison`）は追加しない

### 公開モジュール（許可リスト）

他のパッケージから import してよいのは、次のモジュールだけ。それ以外はすべて非公開として扱う（許可リスト方式）。

| パッケージ | 公開モジュール | 備考 |
|---|---|---|
| `spots` | `models`（DTO・列挙）、`service`（読み取り関数のみ） | 書き込み関数は `spots.router` 専用 |
| `conditions` | `models`、`service`（型として）、`dependencies` | `app.state.*` には直接触れず、`get_conditions_service` 経由で取得する |
| `comparison` | なし | 最下流の葉 |
| 全機能 | `feature` | `app/main.py` だけが import する |

境界を越えて受け渡すのは DTO（frozen な Pydantic モデルか dataclass）だけにする。ORM エンティティ、httpx クライアント、`Session` を返り値として外に出さない。

## Layer Roles (inside a feature package)

各機能は、必要なレイヤーだけを持つ。依存は表の上から下へ向かい、**各モジュールは自分より上の層だけを import する**。

| # | 層 | 役割 | 純粋? | 例 |
|---|---|---|---|---|
| 1 | `models` | 公開 DTO・列挙・ラベル表・公開例外 | ✓ | `SpotDTO`、`MarineConditions` |
| 2 | `settings` / `config` | 設定モデルと読み込み | 読み込み関数だけ I/O | `ConditionsSettings`、`ComparisonConfig` |
| 3 | `parsing/*` / `domain/*` / 判断ロジック | パース、算出、採点 | ✓ | `jma_tide`、`tide_phase`、`scoring` |
| 4 | `orm` | テーブル定義（非公開） | – | `SpotRecord`、キャッシュテーブル |
| 5 | `schemas` | フォーム入力の検証（非公開） | ✓ | `SpotInput` |
| 6 | `clients` / `cache` / `stations` / `fetcher` | 外部 I/O のアダプタ。注入できる形にする | ✗ | `OpenMeteoClient`、`ConditionsCache` |
| 7 | `assembler` / `grid_builder` | 取得結果 → DTO・表示モデルの組み立て | ✓ | `ConditionsAssembler` |
| 8 | `service` | 公開入口。検証、I/O の調停、キャッシュ方針 | ✗ | `ConditionsService`、`spots.service` |
| 9 | `dependencies` | FastAPI 依存（`app.state` から取り出す） | – | `get_conditions_service` |
| 10 | `router` | HTTP・HTML・htmx。他機能の公開サービスを呼ぶのはここだけ | ✗ | `/spots`、`/compare` |
| 11 | `feature` | `FeatureModule` の定義、起動・終了フック、ORM の登録 | – | `SPOTS_FEATURE` |

- **純粋層（1, 3, 5, 7）** は DB・HTTP・ファイル・現在時刻に触れない。時刻は引数で受け取る。import してよいのは標準ライブラリ、Pydantic、上位の純粋層、`app.core.time` / `app.core.geo` の定数と関数だけ
- **層 6** は HTTP・DB の取得と保存だけを行い、判断ロジックを持たない
- **service** は `Session` を直接使ってよい（リポジトリ層は設けない）。ただし ORM エンティティは service の外に出さない
- **router** はビジネス判断を持たない。入力を受け取り、service・純粋ロジックを呼び、テンプレートに渡す
- **feature** は最も外側に置く。組み立て（クライアント生成、`app.state` への登録）はここの起動フックで行う

### 例: 正しい依存と違反

```python
# app/comparison/router.py — OK: router が上流の公開サービスを呼ぶ
from app.spots.service import list_comparison_targets
from app.conditions.dependencies import get_conditions_service

# app/comparison/scoring.py — NG: 純粋層が上流サービスや I/O に触れる
from app.conditions.service import ConditionsService   # 違反（層 3 → 他機能の service）

# app/conditions/domain/tide_phase.py — NG: 純粋層が下位の I/O 層を import する
from app.conditions.cache import ConditionsCache        # 違反（層 3 → 層 6）

# app/spots/service.py — NG: service が router を import する
from app.spots.router import router                     # 違反（層 8 → 層 10）
```

## Composition & Lifecycle

- 機能を組み込む手順: `app/<feature>/feature.py` に `<NAME>_FEATURE = FeatureModule(...)` を定義し、`app/main.py` に「import 1 行」と「`DEFAULT_FEATURES` への追加 1 要素」を足すだけにする
- `DEFAULT_FEATURES` は依存の順（spots → conditions → comparison）に並べる。起動フックはこの順で、終了フックは逆順で実行される
- `feature.py` が自機能の `orm` を import することで、テーブルが `Base.metadata` に登録される。`init_db` が 1 回の `create_all` で全テーブルを作る
- 長寿命のオブジェクト（httpx クライアント、サービス）は、起動フックで生成して `app.state` に置き、`dependencies` 経由で取り出す。モジュールの大域変数にエンジンやクライアントを置かない

## Enforcement

| 規約 | 検査方法 |
|---|---|
| パッケージ間の依存（上の表） | 各 spec の境界テスト（構文木で import を静的に検査）。`tests/<feature>/` に置く |
| 公開モジュールの許可リスト | 同上（`comparison` は許可リスト方式で検査する） |
| パッケージ内のレイヤー順序 | **レビューで確認する**（違反はエラー扱い）。自動検査は現時点ではない |
| 純粋層が I/O を持たないこと | 単体テストをモック・ネットワーク・DB なしで実行できることで担保する |

- 新しい機能パッケージを追加するときは、そのパッケージ用の境界テスト（禁止モジュールを import すると失敗するもの）を必ず加える
- パッケージ内の順序も自動で検査したくなった場合は、import-linter の `layers` 契約を `pyproject.toml` に追加する（未導入）

## When to Revisit

次の場合は、ポート（`Protocol`）の追加やヘキサゴナルへの移行を再検討し、このファイルを更新する:
- 同じ種類の外部ソース（予報、潮位）が 2 実装以上になった
- 永続化先を SQLite 以外に差し替える必要が出た
- HTTP 以外の入口（CLI、バッチ、JSON API）が加わった

---
_created_at: 2026-12-09 — 各 spec design の Dependency Direction / Allowed Dependencies を統合して作成_
