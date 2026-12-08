"""全機能で共有する単一の Jinja2 テンプレート環境。

- 探索ディレクトリは ``app/core/templates`` を先頭に、``app/*/templates`` のうち存在するものを
  名前順に並べる。パスは ``__file__`` から求めた絶対パス（起動時のカレントディレクトリに依存しない）
- 機能テンプレートは ``app/<feature>/templates/<feature>/...`` に置き、``<feature>/...`` の名前で
  参照する（名前衝突を防ぐ規約）。画面は ``base.html`` を継承する
- 機能固有の値（``SpotType`` など）は Jinja のグローバルに登録しない。各ルーターがコンテキストで渡す
- 自動エスケープは有効のまま使う（名前・メモは利用者入力）
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates

APP_DIR: Path = Path(__file__).resolve().parent.parent
CORE_TEMPLATES_DIR: Path = APP_DIR / "core" / "templates"


def discover_template_dirs(app_dir: Path) -> list[Path]:
    """``app_dir/core/templates`` と、存在する ``app_dir/*/templates`` を探索順に返す。"""
    core = app_dir / "core" / "templates"
    feature_dirs = sorted(
        path for path in app_dir.glob("*/templates") if path.is_dir() and path.parent.name != "core"
    )
    return [core, *feature_dirs]


def build_templates(app_dir: Path = APP_DIR) -> Jinja2Templates:
    """``app_dir`` 配下のテンプレートディレクトリを探索する ``Jinja2Templates`` を作る。"""
    return Jinja2Templates(directory=discover_template_dirs(app_dir.resolve()))


templates: Jinja2Templates = build_templates()
