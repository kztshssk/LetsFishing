"""Composition root。``uv run uvicorn app.main:app`` で起動する。

機能の追加は「``app/<feature>/feature.py`` からの import 1行」と「``DEFAULT_FEATURES`` への
1要素の追加」だけで行う。意図した最終順序は spots → conditions → comparison
（依存される側が先に起動し、後に終了する）。
"""

from app.comparison.feature import COMPARISON_FEATURE
from app.conditions.feature import CONDITIONS_FEATURE
from app.core.app_factory import create_app
from app.core.features import FeatureModule
from app.spots.feature import SPOTS_FEATURE

DEFAULT_FEATURES: list[FeatureModule] = [SPOTS_FEATURE, CONDITIONS_FEATURE, COMPARISON_FEATURE]

app = create_app(features=DEFAULT_FEATURES)
