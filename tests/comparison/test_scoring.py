"""ScoringEngine（採点項目と風向関係の判定）の単体テスト。

2.3: 風速・風向き・波高・降水の採点項目と、風向と海側の方位の関係の判定
（3.2, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 7.1, 8.2）。
"""

from datetime import datetime
from typing import Any

import pytest

from app.comparison.config import (
    DEFAULT_CONFIG_PATH,
    ScoringConfig,
    load_comparison_config,
)
from app.comparison.scoring import (
    HourInputs,
    ScoreItem,
    ScoreItemKey,
    SpotProfile,
    WindRelation,
    angular_difference_deg,
    classify_wind_relation,
    score_precipitation,
    score_wave,
    score_wind_relation,
    score_wind_speed,
)
from app.core.time import JST
from app.spots.models import SpotType

AT = datetime(2026, 12, 10, 7, 0, tzinfo=JST)


@pytest.fixture(scope="module")
def cfg() -> ScoringConfig:
    """同梱の既定設定の採点部分（値は design.md の既定値の表と同じ）。"""
    return load_comparison_config(DEFAULT_CONFIG_PATH).scoring


def _inputs(**overrides: Any) -> HourInputs:
    values: dict[str, Any] = {
        "time": AT,
        "wind_speed_ms": 3.0,
        "wind_direction_deg": 180.0,
        "precipitation_mm": 0.0,
        "wave_height_m": 0.3,
        "far_grid_distance_km": None,
        "tide_extremes": None,
        "tide_phase": None,
        "sunrise": None,
        "sunset": None,
    }
    values.update(overrides)
    return HourInputs(**values)


def _spot(spot_type: SpotType = SpotType.BREAKWATER, sea: int = 180) -> SpotProfile:
    return SpotProfile(spot_type=spot_type, sea_bearing_deg=sea)


def _assert_missing(item: ScoreItem, key: ScoreItemKey) -> None:
    assert item.key is key
    assert item.points == 0
    assert item.missing is True
    assert item.value_text is None
    assert item.explanation == "データなし"


# --- 列挙 ------------------------------------------------------------------------


def test_score_item_keys_are_declared_in_display_order() -> None:
    assert [k.value for k in ScoreItemKey] == [
        "wind_speed",
        "wind_relation",
        "wave",
        "precipitation",
        "tide_movement",
        "tide_phase",
        "mazume",
    ]


def test_wind_relation_values() -> None:
    assert {r.value for r in WindRelation} == {"onshore", "offshore", "cross"}


# --- angular_difference_deg ------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (359.0, 1.0, 2.0),
        (1.0, 359.0, 2.0),
        (0.0, 180.0, 180.0),
        (90.0, 270.0, 180.0),
        (10.0, 10.0, 0.0),
        (0.0, 360.0, 0.0),
        (350.0, 100.0, 110.0),
        (45.5, 0.0, 45.5),
    ],
)
def test_angular_difference_is_shortest_arc(a: float, b: float, expected: float) -> None:
    assert angular_difference_deg(a, b) == pytest.approx(expected)


# --- classify_wind_relation ------------------------------------------------------


@pytest.mark.parametrize(
    ("wind_from", "sea", "expected"),
    [
        # 海側が南（180°）: 南から吹く風は海から陸へ → 向かい風
        (180.0, 180, WindRelation.ONSHORE),
        (225.0, 180, WindRelation.ONSHORE),  # 差 45° はちょうど境界 → 向かい風
        (225.1, 180, WindRelation.CROSS),
        (315.0, 180, WindRelation.OFFSHORE),  # 差 135° はちょうど境界 → 追い風
        (314.9, 180, WindRelation.CROSS),
        (0.0, 180, WindRelation.OFFSHORE),
        (90.0, 180, WindRelation.CROSS),
        # 359° と 1° の差は 2°
        (359.0, 1, WindRelation.ONSHORE),
        (1.0, 359, WindRelation.ONSHORE),
        (181.0, 359, WindRelation.OFFSHORE),
    ],
)
def test_classify_wind_relation(
    cfg: ScoringConfig, wind_from: float, sea: int, expected: WindRelation
) -> None:
    assert classify_wind_relation(wind_from, sea, cfg.wind_relation) is expected


# --- 風速（5.2） -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("speed", "points"),
    [
        (0.0, 10),
        (2.0, 10),  # 境界は帯に含む
        (2.01, 5),
        (4.0, 5),
        (6.0, 0),
        (8.0, -10),
        (8.01, -25),
    ],
)
def test_wind_speed_bands(cfg: ScoringConfig, speed: float, points: int) -> None:
    item = score_wind_speed(_inputs(wind_speed_ms=speed), _spot(), cfg)
    assert item.key is ScoreItemKey.WIND_SPEED
    assert item.label_ja == "風速"
    assert item.points == points
    assert item.missing is False


def test_wind_speed_evidence(cfg: ScoringConfig) -> None:
    item = score_wind_speed(_inputs(wind_speed_ms=3.14), _spot(), cfg)
    assert item.value_text == "3.1 m/s"
    assert item.explanation == "風速 3.1 m/s"


def test_wind_speed_missing(cfg: ScoringConfig) -> None:
    item = score_wind_speed(_inputs(wind_speed_ms=None), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.WIND_SPEED)
    assert item.label_ja == "風速"


# --- 風向き（3.2, 5.3, 5.4, 5.5） ---------------------------------------------------


@pytest.mark.parametrize(
    ("spot_type", "wind_from", "points"),
    [
        (SpotType.BREAKWATER, 180.0, -10),  # 向かい風 ×1.0
        (SpotType.ROCKY, 180.0, -15),  # 向かい風 ×1.5（−10 → −15）
        (SpotType.SURF, 180.0, -15),
        (SpotType.BREAKWATER, 0.0, 5),  # 追い風 ×1.0
        (SpotType.ROCKY, 0.0, 8),  # 追い風 5 ×1.5 = 7.5 → half-up で 8
        (SpotType.ROCKY, 90.0, 0),  # 横風
    ],
)
def test_wind_relation_points_with_type_weight(
    cfg: ScoringConfig, spot_type: SpotType, wind_from: float, points: int
) -> None:
    item = score_wind_relation(
        _inputs(wind_speed_ms=6.2, wind_direction_deg=wind_from),
        _spot(spot_type, sea=180),
        cfg,
    )
    assert item.key is ScoreItemKey.WIND_RELATION
    assert item.label_ja == "風向き"
    assert item.points == points
    assert item.missing is False


def test_wind_relation_half_up_rounding_of_negative_points(cfg: ScoringConfig) -> None:
    # −5 × 1.5 = −7.5 → floor(−7.5 + 0.5) = −7
    custom = cfg.model_copy(
        update={"wind_relation": cfg.wind_relation.model_copy(update={"onshore_points": -5})}
    )
    item = score_wind_relation(
        _inputs(wind_speed_ms=6.0, wind_direction_deg=180.0),
        _spot(SpotType.ROCKY, sea=180),
        custom,
    )
    assert item.points == -7


def test_wind_relation_explanations(cfg: ScoringConfig) -> None:
    onshore = score_wind_relation(
        _inputs(wind_speed_ms=6.2, wind_direction_deg=200.0),
        _spot(SpotType.ROCKY, sea=180),
        cfg,
    )
    assert onshore.explanation == "向かい風 6.2 m/s（磯 ×1.5）"
    assert onshore.value_text == "6.2 m/s・風向 200°（海側 180°）"

    offshore = score_wind_relation(
        _inputs(wind_speed_ms=3.0, wind_direction_deg=0.0),
        _spot(SpotType.BREAKWATER, sea=180),
        cfg,
    )
    assert offshore.explanation == "追い風 3.0 m/s（堤防 ×1）"

    cross = score_wind_relation(
        _inputs(wind_speed_ms=3.0, wind_direction_deg=90.0),
        _spot(SpotType.SURF, sea=180),
        cfg,
    )
    assert cross.explanation == "横風 3.0 m/s"


@pytest.mark.parametrize("speed", [0.0, 1.4, 1.99])
def test_light_wind_gives_zero_points_but_keeps_relation(cfg: ScoringConfig, speed: float) -> None:
    item = score_wind_relation(
        _inputs(wind_speed_ms=speed, wind_direction_deg=180.0),
        _spot(SpotType.ROCKY, sea=180),
        cfg,
    )
    assert item.points == 0
    assert item.missing is False
    assert item.explanation == f"微風 {speed:.1f} m/s のため判定なし（向かい風）"


def test_wind_at_min_speed_is_scored(cfg: ScoringConfig) -> None:
    item = score_wind_relation(
        _inputs(wind_speed_ms=2.0, wind_direction_deg=180.0),
        _spot(SpotType.ROCKY, sea=180),
        cfg,
    )
    assert item.points == -15


@pytest.mark.parametrize(("speed", "direction"), [(None, 180.0), (5.0, None), (None, None)])
def test_wind_relation_missing(
    cfg: ScoringConfig, speed: float | None, direction: float | None
) -> None:
    item = score_wind_relation(
        _inputs(wind_speed_ms=speed, wind_direction_deg=direction), _spot(), cfg
    )
    _assert_missing(item, ScoreItemKey.WIND_RELATION)
    assert item.label_ja == "風向き"


# --- 波高（5.6, 8.2） --------------------------------------------------------------


@pytest.mark.parametrize(
    ("spot_type", "points"),
    [
        (SpotType.BREAKWATER, -5),
        (SpotType.ROCKY, -15),
        (SpotType.SURF, -10),
    ],
)
def test_same_wave_height_scores_differently_by_spot_type(
    cfg: ScoringConfig, spot_type: SpotType, points: int
) -> None:
    item = score_wave(_inputs(wave_height_m=1.2), _spot(spot_type), cfg)
    assert item.key is ScoreItemKey.WAVE
    assert item.label_ja == "波高"
    assert item.points == points
    assert item.missing is False


@pytest.mark.parametrize(
    ("height", "points"),
    [(0.5, 10), (0.51, 0), (1.0, 0), (1.5, -15), (1.51, -30)],
)
def test_wave_band_boundaries_rocky(cfg: ScoringConfig, height: float, points: int) -> None:
    item = score_wave(_inputs(wave_height_m=height), _spot(SpotType.ROCKY), cfg)
    assert item.points == points


def test_wave_explanation_names_type_standard(cfg: ScoringConfig) -> None:
    item = score_wave(_inputs(wave_height_m=1.2), _spot(SpotType.ROCKY), cfg)
    assert item.value_text == "1.2 m"
    assert item.explanation == "波高 1.2 m（磯の基準）"


def test_wave_explanation_mentions_far_grid(cfg: ScoringConfig) -> None:
    item = score_wave(
        _inputs(wave_height_m=1.2, far_grid_distance_km=8.34),
        _spot(SpotType.ROCKY),
        cfg,
    )
    assert item.points == -15
    assert item.explanation == "波高 1.2 m（磯の基準）。予報地点が 8.3 km 離れた沖合の値"


def test_wave_missing(cfg: ScoringConfig) -> None:
    item = score_wave(_inputs(wave_height_m=None, far_grid_distance_km=8.3), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.WAVE)
    assert item.label_ja == "波高"


# --- 降水（5.7） -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mm", "points"),
    [(0.0, 0), (0.01, -5), (1.0, -5), (3.0, -10), (3.01, -20)],
)
def test_precipitation_bands(cfg: ScoringConfig, mm: float, points: int) -> None:
    item = score_precipitation(_inputs(precipitation_mm=mm), _spot(), cfg)
    assert item.key is ScoreItemKey.PRECIPITATION
    assert item.label_ja == "降水"
    assert item.points == points
    assert item.missing is False


def test_precipitation_evidence(cfg: ScoringConfig) -> None:
    item = score_precipitation(_inputs(precipitation_mm=0.5), _spot(), cfg)
    assert item.value_text == "0.5 mm"
    assert item.explanation == "降水 0.5 mm"


def test_precipitation_missing(cfg: ScoringConfig) -> None:
    item = score_precipitation(_inputs(precipitation_mm=None), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.PRECIPITATION)
    assert item.label_ja == "降水"


# --- 決定性 ------------------------------------------------------------------------


def test_items_are_deterministic(cfg: ScoringConfig) -> None:
    inputs = _inputs(wind_speed_ms=6.2, wind_direction_deg=200.0, wave_height_m=1.2)
    spot = _spot(SpotType.ROCKY)
    for scorer in (score_wind_speed, score_wind_relation, score_wave, score_precipitation):
        assert scorer(inputs, spot, cfg) == scorer(inputs, spot, cfg)
