# LetsFishing

このプロジェクトは stbdd プラグインの仕様駆動開発で進める。ワークフローの規則はプラグインが読み込むので、ここにはこのプロジェクト固有のことだけを書く。

- stbdd の導入方法: https://github.com/kztshssk/stbdd の README を参照
- 顧客への納品物は `uv run python scripts/export_delivery.py` で作る。許可リストに載せたパスだけを書き出すので、このファイル、`.claude/`、`scripts/` は納品されない
- 納品すべき新しいトップレベルのパスを追加したら、`scripts/export_delivery.py` の `ALLOWLIST` にも加える
