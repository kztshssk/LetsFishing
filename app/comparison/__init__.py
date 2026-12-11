"""釣り場の比較（spot-comparison）。

比較対象の釣り場を、日付・時間帯ごとの条件値と釣りやすさのスコア（参考値）で並べて表示する。

- 上流への依存は一方向: ``app.spots.service``（``list_comparison_targets`` / ``get_spot``）と
  ``app.spots.models``、``app.conditions`` の公開モジュール（``models`` / ``service`` /
  ``dependencies``）、``app.core`` だけを使う。上流の状態は変更しない
- テンプレートは ``templates/comparison/...`` に置き、``comparison/...`` の名前で参照する
  （``app.core.templating`` がインポート時に ``app/comparison/templates`` を探索する）
- 静的ファイル（CSS・JS）は ``static/`` に置く
- ``feature`` は ``app/main.py`` だけがインポートする
"""
