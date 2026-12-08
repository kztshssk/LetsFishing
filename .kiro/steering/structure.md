# Project Structure

> 新規プロジェクトのため、ここに書くのは採用予定の構成方針。詳細なパスは各 spec の design で確定させ、確定したらこのファイルと同期する。

## Organization Philosophy

**機能領域ごと（feature-first）に分け、各領域の中をレイヤーに分ける。**

roadmap の Boundary Strategy に合わせて、変更される理由が異なる3つの領域をパッケージとして分ける。

- `spots`: 釣り場データ（ユーザーが入力するもの）。spot-registry が担当する
- `conditions`: 外部条件データ（取得・正規化・キャッシュ）。marine-conditions が担当する
- `comparison`: 判断支援（比較・採点・表示）。spot-comparison が担当する

アプリの骨格、DB の初期化、共通レイアウト、出典フッターは共通基盤（`core` など）に置く。共通基盤は spot-registry が最初に用意する。

## Directory Patterns

### 機能パッケージ
**Location**: `app/<feature>/`
**Purpose**: 1つの機能領域に属するモデル、サービス、ルーター、テンプレートを1か所にまとめる
**Example**: `app/conditions/` の中に、外部ソース別のクライアント（Forecast、Marine、気象庁潮位表）、正規化、キャッシュ、公開サービスを置く

### 公開サービスインターフェース
**Location**: 各機能パッケージの service モジュール
**Purpose**: 他の領域から呼んでよい唯一の入口。領域の外へは DTO（Pydantic モデルか dataclass）を返し、ORM のエンティティは渡さない
**Example**: `comparison` は `spots` から釣り場の一覧（座標、種別、方位）を受け取り、`conditions` から時間別・日別の条件データを受け取る

### 外部クライアント
**Location**: 担当する機能パッケージの中（`app/conditions/` など）
**Purpose**: HTTP の取得とパースだけを行う。テストで差し替えられるよう、注入できる形にする

### テンプレート
**Location**: 共通レイアウトは共通の場所に、機能固有の画面や htmx の部分テンプレートは各機能の近くに置く
**Purpose**: ページ全体と、htmx で差し替える部分 HTML を分ける

### テスト
**Location**: `tests/` の下を機能パッケージと同じ構成にする。外部データのサンプルはフィクスチャとして置く

## Naming Conventions

- **Files / modules**: snake_case（例: `tide_table.py`）
- **Classes**: PascalCase（例: `Spot`、`HourlyConditions`）
- **Functions / variables**: snake_case。数値には単位を付ける（`_ms`、`_cm`、`_deg`、`_m`）
- **Templates**: snake_case.html。htmx の部分テンプレートは区別できる名前か置き場所にする（例: `partials/`）
- **Enums**: 釣り場種別などのドメイン用語は英語の識別子にし、日本語の表示ラベルと対応付ける（例: `breakwater`→堤防、`rocky`→磯、`surf`→サーフ）

## Import Organization

```python
# 標準ライブラリ → サードパーティ → アプリ内（絶対インポート）
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter

from app.spots.service import list_comparison_targets      # 他領域は公開サービスだけを使う
from app.conditions.models import HourlyConditions          # 他領域の DTO は使ってよい
```

- アプリ内のインポートは `app.` から始まる絶対インポートにする
- 他の領域の内部モジュール（ORM エンティティ、クライアント、リポジトリ）はインポートしない

## Code Organization Principles

- **依存の向き**: `comparison` → `spots` / `conditions`。逆向きの依存と、`spots` ⇄ `conditions` の相互依存は持たない。`conditions` は座標と観測地点の上書きコードを引数として受け取る
- **純粋なドメインロジック**: スコアリング、潮回りの算出、固定長のパースは I/O を持たない関数にし、単体テストで検証する
- **時刻**: 内部では timezone-aware な Asia/Tokyo の datetime で扱う。naive な datetime は使わない
- **設定**: 採点のしきい値・重み、キャッシュの TTL などは設定ファイルや設定モデルに外出しする

---
_ファイルの一覧ではなくパターンを記す。パターンに沿った新規ファイルを追加しても、このファイルの更新は不要_
