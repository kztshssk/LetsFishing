"""比較機能の登録データ（``COMPARISON_FEATURE``）。``app/main.py`` だけがインポートする。

- ルーター（``/compare`` ほか）、静的ファイル（``/static/comparison``）、ナビ項目「比較」を持つ
- 起動フック ``validate_config_on_startup``: 採点設定を読み込んで検証する。不正なら
  ``ComparisonConfigError`` をそのまま送出し、アプリの起動を止める（9.4）
- 終了フックは持たない（後始末する資源がない）。追加の出典も登録しない
  （必須 3 件はコアが常にフッターに表示する）
"""

from pathlib import Path
from typing import Final

from fastapi import FastAPI

from app.comparison.config import get_comparison_config
from app.comparison.router import router
from app.core.features import FeatureModule, StaticMount
from app.core.layout import NavItem

COMPARISON_STATIC_DIR: Final[Path] = Path(__file__).resolve().parent / "static"


def validate_config_on_startup(app: FastAPI) -> None:
    """起動時に設定を読み込み、不正なら起動を失敗させる。

    ``app`` は使わない（共通基盤の起動フックの型に合わせて受け取る）。
    """
    del app
    get_comparison_config()


COMPARISON_FEATURE: Final[FeatureModule] = FeatureModule(
    name="comparison",
    routers=(router,),
    static_mounts=(StaticMount("/static/comparison", COMPARISON_STATIC_DIR, "comparison-static"),),
    nav_items=(NavItem("比較", "/compare", 20),),
    startup_hooks=(validate_config_on_startup,),
)
