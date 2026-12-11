"""満干の時刻列から、ある時刻の潮の動きを相対的に判定する（TideView, 3.1, 4.2）。

潮位の値や基準面には依存せず、満潮・干潮の時刻と種別だけを使う。取得期間全体の満干を
1 列にまとめて判定するため、日付をまたぐ時刻（前日の満干の後など）も判定できる。

I/O を持たない純粋モジュール。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.conditions.models import DailyConditions, TideExtreme


class ExtremeKind(StrEnum):
    """満干の種別。"""

    HIGH = "high"  # 満潮
    LOW = "low"  # 干潮


class TideMovement(StrEnum):
    """ある時刻の潮の動き。"""

    RISING = "rising"  # 上げ
    FALLING = "falling"  # 下げ
    NEAR_HIGH = "near_high"  # 満潮付近
    NEAR_LOW = "near_low"  # 干潮付近


@dataclass(frozen=True)
class ExtremePoint:
    """満潮・干潮の 1 回分（種別付き）。"""

    time: datetime
    kind: ExtremeKind
    tide_cm: float
    estimated: bool


def _to_point(extreme: TideExtreme, kind: ExtremeKind) -> ExtremePoint:
    return ExtremePoint(
        time=extreme.time,
        kind=kind,
        tide_cm=extreme.tide_cm,
        estimated=extreme.estimated,
    )


def extremes_from_daily(daily: Sequence[DailyConditions]) -> tuple[ExtremePoint, ...]:
    """全日の満潮・干潮を時刻昇順の 1 列にまとめる。潮汐データがなければ空。"""
    points: list[ExtremePoint] = []
    for day in daily:
        points.extend(_to_point(e, ExtremeKind.HIGH) for e in day.high_tides)
        points.extend(_to_point(e, ExtremeKind.LOW) for e in day.low_tides)
    return tuple(sorted(points, key=lambda p: p.time))


def classify_tide_movement(
    at: datetime, extremes: Sequence[ExtremePoint], near_minutes: int
) -> TideMovement | None:
    """``at`` の潮の動きを判定する。

    - ``near_minutes`` 分以内（境界を含む）に満潮があれば満潮付近、干潮があれば干潮付近
      （両方なら近い方。同じ距離なら時刻の早い方）
    - それ以外は直前の満干が干潮なら上げ、満潮なら下げ。直前がなければ直後の満干が満潮なら
      上げ、干潮なら下げ
    - 満干がなければ ``None``
    """
    if not extremes:
        return None
    ordered = sorted(extremes, key=lambda p: p.time)

    window = timedelta(minutes=near_minutes)
    nearest = min(ordered, key=lambda p: abs(p.time - at))
    if abs(nearest.time - at) <= window:
        return TideMovement.NEAR_HIGH if nearest.kind is ExtremeKind.HIGH else TideMovement.NEAR_LOW

    previous = [p for p in ordered if p.time <= at]
    if previous:
        last = previous[-1]
        return TideMovement.RISING if last.kind is ExtremeKind.LOW else TideMovement.FALLING
    upcoming = ordered[0]
    return TideMovement.RISING if upcoming.kind is ExtremeKind.HIGH else TideMovement.FALLING
