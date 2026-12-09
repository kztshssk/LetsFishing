"""釣り場機能の登録データ（``SPOTS_FEATURE``）。``app/main.py`` の ``DEFAULT_FEATURES`` に組み込む。

``app.spots.orm`` を import して ``spots`` テーブルを ``Base.metadata`` に登録する
（lifespan の ``init_db`` が1回の ``create_all`` でテーブルを作れるようにするため）。
"""

from pathlib import Path

import app.spots.orm  # noqa: F401  （spots テーブルを Base.metadata に登録する）
from app.core.features import FeatureModule, StaticMount
from app.core.layout import NavItem
from app.spots.router import router

SPOTS_STATIC_DIR: Path = Path(__file__).resolve().parent / "static"

SPOTS_FEATURE = FeatureModule(
    name="spots",
    routers=(router,),
    static_mounts=(StaticMount("/static/spots", SPOTS_STATIC_DIR, "spots-static"),),
    nav_items=(NavItem("釣り場", "/spots", 10),),
)
