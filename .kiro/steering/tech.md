# Technology Stack

> 新規プロジェクト（2026-12-08 時点でコードなし）。以下は roadmap の Approach Decision に基づく採用方針。実装が始まったら `/kiro-steering` で実態と同期する。

## Architecture

サーバー側で描画するモノリシックな Web アプリ。

- FastAPI が HTML（Jinja2）と htmx 用の部分 HTML を返す。SPA にはしない
- 外部データはすべてサーバー側で取得し、SQLite にキャッシュする。気象庁の潮位表は CORS に対応していないため、ブラウザから直接取得しない
- 機能は「釣り場データ」「外部条件データ」「判断支援」の3領域に分ける。領域間は公開しているサービス層のインターフェースだけで連携する

## Core Technologies

- **Language**: Python 3.12+
- **Web Framework**: FastAPI（ASGI、uvicorn）
- **Templates / UI**: Jinja2 + htmx。地図は Leaflet + OpenStreetMap タイル
- **Database**: SQLite（ORM は SQLAlchemy 2.x 系か SQLModel。spot-registry の design で確定する）

## Key Libraries

- **httpx**: 外部 API クライアント。テストではモックに差し替える（respx など）
- **Pydantic v2**: 領域間で受け渡す DTO と設定の検証
- **astral**: 日の出・日の入りの計算
- **zoneinfo**（標準ライブラリ）: Asia/Tokyo の扱い

## Development Standards

### Type Safety
- 型ヒントを必須とする。領域境界のデータは Pydantic モデルか dataclass で明示する
- 単位はフィールド名か型で明示する（例: `wind_speed_ms`、`tide_cm`）。欠損値は `None` で表し、0 や番兵値（9999 など）を上位に漏らさない

### Code Quality
- ruff（lint と format）を使う
- スコア計算や潮回りの算出などのドメインロジックは純粋関数にし、I/O から分離する

### Testing
- pytest を使う
- 外部 API は必ずモックし、テストからネットワークに出ない
- 気象庁潮位表の固定長パースや潮回りの算出は、実データの断片をフィクスチャにして検証する

## Development Environment

### Required Tools
- Python 3.12+、パッケージ管理は uv を想定

### Common Commands
```bash
# Dev:  uv run uvicorn app.main:app --reload
# Test: uv run pytest
# Lint: uv run ruff check . && uv run ruff format --check .
```

## Key Technical Decisions

- **FastAPI + Python を選んだ理由**: データの取得・数値処理・スコア調整を Python で書きやすい。サーバー側から気象庁データを取得できる。仲間と URL で共有できる（Next.js 案とブラウザ完結 SPA 案は不採用。理由は roadmap に記載）
- **キャッシュ方針**: 外部 API の負荷とレート制限（Open-Meteo は約10,000回/日、600回/分）を避けるため、予報は 1〜3 時間、潮位表は年単位でキャッシュする
- **データソースを混ぜない**: 潮位の主ソースは気象庁（潮位表基準面、cm）。Open-Meteo の `sea_level_height_msl` は基準面が異なるので、フォールバックとしてだけ使い、同じグラフには混ぜない
- **データの出どころを保持する**: Open-Meteo Marine が実際に返した格子点の座標と、釣り場からの距離を保持する。値は「沖合の状況」として扱う
- **出典表示は必須**: 以下を共通フッターなどで常に表示する
  - Open-Meteo（CC BY 4.0）
  - 気象庁（政府標準利用規約 2.0。「出典：気象庁ホームページ（潮位表）を加工して作成」）
  - © OpenStreetMap contributors
- **OSM タイル**: 通常の閲覧にだけ使う。一括の先読みやオフライン用の保存はしない
- **認証なし**: 信頼できる少人数での利用を前提とする

---
_依存パッケージを網羅せず、開発パターンに影響する判断だけを記す_
