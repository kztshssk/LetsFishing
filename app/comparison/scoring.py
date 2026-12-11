"""スコアリングエンジン（ScoringEngine）: 1 釣り場・1 時刻の採点項目と根拠を作る。

- 風向と釣り場の海側の方位の関係（向かい風・追い風・横風）の判定（3.2, 5.3）
- 風速・風向き・波高・降水の採点項目（5.2〜5.7）。欠けた値の項目は 0 点・「データなし」（7.1）
- 遠方格子点の波高は、根拠の説明に距離と沖合の値であることを併記する（8.2）

各採点項目の関数は ``(HourInputs, SpotProfile, ScoringConfig) -> ScoreItem`` の同じ形で、
1 時刻の集計（``score_hour``）はこれらを ``ScoreItemKey`` の宣言順に並べて使う。

I/O・時計・乱数を持たない純粋モジュール。同じ入力と設定から同じ結果を返す（5.11）。
点の丸めは half-up（``math.floor(x + 0.5)``）で、重みを掛けるのは風向関係の項目だけ。
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final

from app.comparison.config import ScoringConfig, WindRelationConfig
from app.comparison.tide_view import ExtremePoint
from app.conditions.models import TidePhase
from app.spots.models import SpotType


class WindRelation(StrEnum):
    """風が吹いてくる方位と釣り場の海側の方位の関係。"""

    ONSHORE = "onshore"  # 向かい風（海から陸へ）
    OFFSHORE = "offshore"  # 追い風（陸から海へ）
    CROSS = "cross"  # 横風


class ScoreItemKey(StrEnum):
    """採点項目。宣言順が表示順で、同点時の優先順。"""

    WIND_SPEED = "wind_speed"  # 風速
    WIND_RELATION = "wind_relation"  # 風向き
    WAVE = "wave"  # 波高
    PRECIPITATION = "precipitation"  # 降水
    TIDE_MOVEMENT = "tide_movement"  # 潮の動き
    TIDE_PHASE = "tide_phase"  # 潮回り
    MAZUME = "mazume"  # まずめ


SCORE_ITEM_LABELS_JA: Final[Mapping[ScoreItemKey, str]] = {
    ScoreItemKey.WIND_SPEED: "風速",
    ScoreItemKey.WIND_RELATION: "風向き",
    ScoreItemKey.WAVE: "波高",
    ScoreItemKey.PRECIPITATION: "降水",
    ScoreItemKey.TIDE_MOVEMENT: "潮の動き",
    ScoreItemKey.TIDE_PHASE: "潮回り",
    ScoreItemKey.MAZUME: "まずめ",
}

MISSING_EXPLANATION: Final[str] = "データなし"

# 根拠の説明文に使う風向関係の名前（画面の表示名は labels が持つ）
_WIND_RELATION_NAMES_JA: Final[Mapping[WindRelation, str]] = {
    WindRelation.ONSHORE: "向かい風",
    WindRelation.OFFSHORE: "追い風",
    WindRelation.CROSS: "横風",
}


@dataclass(frozen=True)
class SpotProfile:
    """採点に使う釣り場の属性。"""

    spot_type: SpotType
    sea_bearing_deg: int  # 海側の方位（0〜359°、北 0° から時計回り）


@dataclass(frozen=True)
class HourInputs:
    """1 時刻の採点の入力（GridBuilder が条件データから取り出す）。"""

    time: datetime  # Asia/Tokyo aware
    wind_speed_ms: float | None
    wind_direction_deg: float | None  # 風が吹いてくる方位
    precipitation_mm: float | None
    wave_height_m: float | None
    far_grid_distance_km: float | None  # 遠方警告の対象のときだけ距離、それ以外 None
    tide_extremes: tuple[ExtremePoint, ...] | None  # 取得窓全体の満干。潮汐なしは None
    tide_phase: TidePhase | None  # その時刻の日付の潮回り
    sunrise: datetime | None
    sunset: datetime | None


@dataclass(frozen=True)
class ScoreItem:
    """1 採点項目の点と根拠。"""

    key: ScoreItemKey
    label_ja: str  # "風速" など
    points: int  # 欠損時 0
    value_text: str | None  # 判定に使った値。欠損時 None
    explanation: str  # 根拠の説明。欠損時 "データなし"
    missing: bool


def round_half_up(value: float) -> int:
    """四捨五入（half-up）で整数にする。"""
    return math.floor(value + 0.5)


def angular_difference_deg(a_deg: float, b_deg: float) -> float:
    """2 つの方位の差（短い側の角度、0〜180°）。359° と 1° の差は 2°。"""
    diff = abs(a_deg - b_deg) % 360.0
    return min(diff, 360.0 - diff)


def classify_wind_relation(
    wind_from_deg: float, sea_bearing_deg: int, cfg: WindRelationConfig
) -> WindRelation:
    """風が吹いてくる方位と海側の方位の角度差から、向かい風・追い風・横風を判定する。

    差が ``onshore_max_deg`` 以下なら向かい風、``offshore_min_deg`` 以上なら追い風、
    それ以外は横風（境界はそれぞれ含む）。
    """
    diff = angular_difference_deg(wind_from_deg, sea_bearing_deg)
    if diff <= cfg.onshore_max_deg:
        return WindRelation.ONSHORE
    if diff >= cfg.offshore_min_deg:
        return WindRelation.OFFSHORE
    return WindRelation.CROSS


# --- 採点項目 ----------------------------------------------------------------------


def _format_number(value: float) -> str:
    return f"{value:.1f}"


def _format_weight(weight: float) -> str:
    return f"{weight:g}"


def _missing_item(key: ScoreItemKey) -> ScoreItem:
    return ScoreItem(
        key=key,
        label_ja=SCORE_ITEM_LABELS_JA[key],
        points=0,
        value_text=None,
        explanation=MISSING_EXPLANATION,
        missing=True,
    )


def _item(key: ScoreItemKey, points: int, value_text: str, explanation: str) -> ScoreItem:
    return ScoreItem(
        key=key,
        label_ja=SCORE_ITEM_LABELS_JA[key],
        points=points,
        value_text=value_text,
        explanation=explanation,
        missing=False,
    )


def score_wind_speed(inputs: HourInputs, spot: SpotProfile, cfg: ScoringConfig) -> ScoreItem:
    """風速を帯域表で採点する（弱いほど高い。5.2）。"""
    speed = inputs.wind_speed_ms
    if speed is None:
        return _missing_item(ScoreItemKey.WIND_SPEED)
    points, _band = cfg.wind_speed.points_for(speed)
    text = f"{_format_number(speed)} m/s"
    return _item(ScoreItemKey.WIND_SPEED, points, text, f"風速 {text}")


def score_wind_relation(inputs: HourInputs, spot: SpotProfile, cfg: ScoringConfig) -> ScoreItem:
    """風向と海側の方位の関係を採点する（3.2, 5.3, 5.4, 5.5）。

    向かい風は ``onshore_points``、追い風は ``offshore_points``、横風は 0 点で、
    種別の重みを掛けて half-up で整数化する。風速が ``min_wind_ms`` 未満なら
    判定は示すが 0 点。風速か風向が欠けていれば「データなし」。
    """
    speed, direction = inputs.wind_speed_ms, inputs.wind_direction_deg
    if speed is None or direction is None:
        return _missing_item(ScoreItemKey.WIND_RELATION)
    rel_cfg = cfg.wind_relation
    relation = classify_wind_relation(direction, spot.sea_bearing_deg, rel_cfg)
    relation_name = _WIND_RELATION_NAMES_JA[relation]
    speed_text = f"{_format_number(speed)} m/s"
    value_text = f"{speed_text}・風向 {direction:.0f}°（海側 {spot.sea_bearing_deg}°）"

    if speed < rel_cfg.min_wind_ms:
        explanation = f"微風 {speed_text} のため判定なし（{relation_name}）"
        return _item(ScoreItemKey.WIND_RELATION, 0, value_text, explanation)
    if relation is WindRelation.CROSS:
        return _item(ScoreItemKey.WIND_RELATION, 0, value_text, f"{relation_name} {speed_text}")

    base = rel_cfg.onshore_points if relation is WindRelation.ONSHORE else rel_cfg.offshore_points
    weight = rel_cfg.type_weights.for_type(spot.spot_type)
    points = round_half_up(base * weight)
    explanation = (
        f"{relation_name} {speed_text}（{spot.spot_type.label_ja} ×{_format_weight(weight)}）"
    )
    return _item(ScoreItemKey.WIND_RELATION, points, value_text, explanation)


def score_wave(inputs: HourInputs, spot: SpotProfile, cfg: ScoringConfig) -> ScoreItem:
    """有義波高を釣り場の種別ごとの帯域表で採点する（5.6）。

    遠方格子点のときは、説明に予報地点までの距離と沖合の値であることを加える（8.2）。
    """
    height = inputs.wave_height_m
    if height is None:
        return _missing_item(ScoreItemKey.WAVE)
    points, _band = cfg.wave.for_type(spot.spot_type).points_for(height)
    text = f"{_format_number(height)} m"
    explanation = f"波高 {text}（{spot.spot_type.label_ja}の基準）"
    if inputs.far_grid_distance_km is not None:
        distance = _format_number(inputs.far_grid_distance_km)
        explanation += f"。予報地点が {distance} km 離れた沖合の値"
    return _item(ScoreItemKey.WAVE, points, text, explanation)


def score_precipitation(inputs: HourInputs, spot: SpotProfile, cfg: ScoringConfig) -> ScoreItem:
    """降水量を帯域表で採点する（多いほど低い。5.7）。"""
    amount = inputs.precipitation_mm
    if amount is None:
        return _missing_item(ScoreItemKey.PRECIPITATION)
    points, _band = cfg.precipitation.points_for(amount)
    text = f"{_format_number(amount)} mm"
    return _item(ScoreItemKey.PRECIPITATION, points, text, f"降水 {text}")
