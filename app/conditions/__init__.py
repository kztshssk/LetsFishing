"""外部条件データ（marine-conditions）。

指定座標・期間の風・天気・波・潮汐・日の出入り・潮回りを、単位と出典付きの DTO で返す。
他領域が使ってよい入口は ``models`` / ``service`` / ``dependencies`` だけで、``feature`` は
``app/main.py`` だけがインポートする。``app.spots`` / ``app.comparison`` はインポートしない。
"""

from app.conditions.attribution import get_attributions
from app.conditions.models import (
    SCHEMA_VERSION,
    TIDE_DATUM_LABELS_JA,
    TIDE_PHASE_LABELS_JA,
    Attribution,
    ConditionsQuery,
    ConditionsQueryError,
    DailyConditions,
    HourlyConditions,
    MarineConditions,
    MarineGridPoint,
    SourceKind,
    SourceState,
    SourceStatus,
    StationSelection,
    TideDatum,
    TideExtreme,
    TideFallbackReason,
    TideInfo,
    TidePhase,
    TideSource,
    TideStationRef,
)
from app.conditions.service import ConditionsService

__all__ = [
    "SCHEMA_VERSION",
    "TIDE_DATUM_LABELS_JA",
    "TIDE_PHASE_LABELS_JA",
    "Attribution",
    "ConditionsQuery",
    "ConditionsQueryError",
    "ConditionsService",
    "DailyConditions",
    "HourlyConditions",
    "MarineConditions",
    "MarineGridPoint",
    "SourceKind",
    "SourceState",
    "SourceStatus",
    "StationSelection",
    "TideDatum",
    "TideExtreme",
    "TideFallbackReason",
    "TideInfo",
    "TidePhase",
    "TideSource",
    "TideStationRef",
    "get_attributions",
]
