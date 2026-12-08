# Roadmap

## Overview
数日後（1〜3日先）の海釣り（堤防・磯・サーフ）の釣り場選びを支援する、自分と仲間向けのPC Webアプリ。現状は天気・風・波を複数サイトで見比べ、潮回り・時合いを別途調べる手間がかかっている。自分で登録した候補釣り場について、風・波・天気・潮汐・日の出入りを1画面に集約し、候補地×日時の比較一覧と参考スコアを表示する。

Python FastAPI + SQLite のサーバーで外部予報（Open-Meteo）と気象庁潮位表を取得・キャッシュし、Jinja2 + htmx の簡易フロントと Leaflet 地図で操作する。

## Approach Decision
- **Chosen**: C. FastAPI + SQLite + 簡易フロント（Jinja2 + htmx、Leaflet + OpenStreetMap タイル）
- **Why**: データ取得・数値処理・スコア調整をPythonで書きやすい。サーバー側で気象庁潮位表（CORS非対応）を取得でき、仲間ともURLで共有できる。
- **Rejected alternatives**:
  - A. Next.js + SQLite — 共有・潮汐取得の要件は満たすが、データ処理をPythonで書きたいため不採用
  - B. ブラウザ完結SPA — 気象庁潮位表をブラウザから取得できず、仲間との釣り場データ共有も難しいため不採用

## Scope
- **In**: 釣り場の登録・編集（地図で位置指定、向き・種別）、1〜3日先の風・波・天気・潮汐・日の出入りの取得とキャッシュ、候補地×日時の比較一覧、条件ベースの参考スコア、データ出典表示
- **Out**: 釣果情報（記録・外部収集とも）、釣り場の自動列挙、ユーザーアカウント・認証、スマホ最適化・ネイティブアプリ、4日以上先の予報、通知

## Constraints
- 個人・少人数の非商用利用（Open-Meteo 無料枠は非商用のみ。約10,000回/日・600回/分）
- 出典表示が必須:
  - Open-Meteo（CC BY 4.0）: 「Weather data by Open-Meteo.com」＋リンク
  - 気象庁（政府標準利用規約 2.0）: 「出典：気象庁ホームページ（潮位表）を加工して作成」
  - OpenStreetMap: 「© OpenStreetMap contributors」。タイルの一括先読み・オフライン利用は禁止
- 外部APIへの負荷を抑えるため、予報は1〜3時間、潮位表は年単位でSQLiteにキャッシュする
- 対象地域は日本沿岸。時刻はすべて Asia/Tokyo で扱う

## Boundary Strategy
- **Why this split**: 「釣り場データ（ユーザー入力）」「外部条件データ（取得・正規化・キャッシュ）」「判断支援（比較・採点・表示）」は変更理由がそれぞれ異なる。登録と条件取得はドメインとしては互いに依存せず（条件取得が依存するのは spot-registry が用意する core 基盤のみ）、ほぼ並行して実装でき、比較画面は両者の公開インターフェースだけを使う。
- **Shared seams to watch**:
  - spot-registry → marine-conditions: 釣り場の座標と、任意で指定する潮位観測地点コードの受け渡し
  - marine-conditions → spot-comparison: 時間別の条件データのスキーマ（単位、欠損値、Open-Meteo が実際に返した格子点、潮位の基準面）
  - 釣り場の「向き（海側の方位）」は spot-registry が持ち、spot-comparison が風向きとの関係の採点に使う

## Specs (dependency order)
- [x] spot-registry -- 候補釣り場の登録・編集・削除（地図で位置指定、種別、海側の方位、メモ）。Dependencies: none
- [x] marine-conditions -- 座標と期間を指定して、時間別の風・波・天気・潮汐・日の出入り・潮回りを取得・正規化・キャッシュする。Dependencies: spot-registry（core 基盤のタスク 1.x のみ。純粋ロジック・パーサ・クライアントは並行実装可）
- [x] spot-comparison -- 候補地×日時の比較一覧と参考スコアの表示。Dependencies: spot-registry, marine-conditions
