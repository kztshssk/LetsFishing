# Brief: spot-registry

## Problem
自分と仲間がよく行く海釣りの候補地が頭の中や個別のメモに散らばっており、条件比較の起点となる「候補リスト」がない。

## Current State
新規プロジェクト。コードはまだない。

## Desired Outcome
- PCのブラウザで、地図をクリックして釣り場を登録・編集・削除できる
- 登録内容は SQLite に保存され、仲間も同じサーバーで同じ一覧を見られる
- 他の spec が、釣り場の一覧と各属性を取得できる

## Approach
FastAPI + SQLite（SQLAlchemy または sqlmodel）。画面は Jinja2 + htmx。地図は Leaflet + OpenStreetMap タイル。

## Scope
- **In**:
  - 釣り場の CRUD
  - 属性: 名前、緯度経度、種別（堤防/磯/サーフ）、海側の方位（0〜359°。風向きとの関係の判定に使う）、メモ
  - 任意で潮位観測地点コードを上書き指定できる
  - 比較対象にするかどうかのフラグ
  - 一覧画面と地図表示
  - 釣り場データを他 spec に渡すサービス層のインターフェース
  - プロジェクトの土台（FastAPI アプリ骨格、DB 初期化、共通レイアウト、出典表示フッター）
- **Out**: 釣り場の自動列挙、写真、釣果記録、ユーザーごとの権限

## Boundary Candidates
- 釣り場エンティティとその永続化
- 地図による位置・方位の入力UI

## Out of Boundary
- 気象・潮汐データの取得（marine-conditions が担当）
- 最寄り潮位観測地点の自動選択（marine-conditions が担当）
- スコア算出・比較表示（spot-comparison が担当）

## Upstream / Downstream
- **Upstream**: なし（OpenStreetMap タイルのみ）
- **Downstream**: marine-conditions（座標・観測地点の上書き指定）、spot-comparison（一覧・種別・方位）

## Existing Spec Touchpoints
- **Extends**: なし
- **Adjacent**: marine-conditions、spot-comparison

## Constraints
- 認証なし。信頼できる少人数で使う前提
- OSM タイルは通常利用のみ（一括先読み・オフライン利用は禁止）。「© OpenStreetMap contributors」を表示する
