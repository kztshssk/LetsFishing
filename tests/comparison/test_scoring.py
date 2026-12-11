"""ScoringEngine（採点項目と風向関係の判定、1 時刻の集計）の単体テスト。

2.3: 風速・風向き・波高・降水の採点項目と、風向と海側の方位の関係の判定
（3.2, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 7.1, 8.2）。
2.4: 潮の動き・潮回り・まずめの採点項目と、1 時刻のスコアの集計
（5.1, 5.8, 5.9, 5.10, 5.11, 6.2, 6.4, 7.1, 7.2, 7.3）。
"""

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.comparison.config import (
    DEFAULT_CONFIG_PATH,
    ScoringConfig,
    load_comparison_config,
)
from app.comparison.scoring import (
    HourInputs,
    HourScore,
    ScoreItem,
    ScoreItemKey,
    SpotProfile,
    WindRelation,
    angular_difference_deg,
    classify_wind_relation,
    score_hour,
    score_mazume,
    score_precipitation,
    score_tide_movement,
    score_tide_phase,
    score_wave,
    score_wind_relation,
    score_wind_speed,
)
from app.comparison.tide_view import ExtremeKind, ExtremePoint
from app.conditions.models import TidePhase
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


# --- 潮の動き（5.8） ---------------------------------------------------------------


def _extreme(
    hour: int, minute: int = 0, kind: ExtremeKind = ExtremeKind.HIGH, *, estimated: bool = False
) -> ExtremePoint:
    return ExtremePoint(
        time=datetime(2026, 12, 10, hour, minute, tzinfo=JST),
        kind=kind,
        tide_cm=150.0,
        estimated=estimated,
    )


@pytest.mark.parametrize(
    ("offset_min", "points"),
    [(0, 8), (120, 8), (-120, 8), (121, 0), (-121, 0), (-60, 8)],
)
def test_tide_movement_window_boundaries(cfg: ScoringConfig, offset_min: int, points: int) -> None:
    high = _extreme(9)
    at = high.time + timedelta(minutes=offset_min)
    item = score_tide_movement(_inputs(time=at, tide_extremes=(high,)), _spot(), cfg)
    assert item.key is ScoreItemKey.TIDE_MOVEMENT
    assert item.points == points
    assert item.missing is False
    assert item.label_ja == "潮の動き"


def test_tide_movement_within_window_explains_nearest_extreme(cfg: ScoringConfig) -> None:
    extremes = (
        _extreme(2, 30, ExtremeKind.LOW),
        _extreme(6, 12),
        _extreme(12, 40, ExtremeKind.LOW),
    )
    item = score_tide_movement(_inputs(tide_extremes=extremes), _spot(), cfg)  # 07:00
    assert item.points == 8
    assert item.value_text == "満潮 06:12"
    assert item.explanation == "満潮 06:12 の前後 2 時間"


def test_tide_movement_low_tide_and_estimated(cfg: ScoringConfig) -> None:
    low = _extreme(8, 0, ExtremeKind.LOW, estimated=True)
    item = score_tide_movement(_inputs(tide_extremes=(low,)), _spot(), cfg)
    assert item.points == 8
    assert item.value_text == "干潮 08:00（推定）"
    assert item.explanation == "干潮 08:00 の前後 2 時間（推定）"


def test_tide_movement_outside_window(cfg: ScoringConfig) -> None:
    extremes = (_extreme(1, 0, ExtremeKind.LOW), _extreme(13, 30))
    item = score_tide_movement(_inputs(tide_extremes=extremes), _spot(), cfg)  # 07:00
    assert item.points == 0
    assert item.missing is False
    assert item.value_text == "直近の満干 干潮 01:00"
    assert item.explanation == "満干の前後 2 時間の外"


def test_tide_movement_uses_extreme_of_previous_day(cfg: ScoringConfig) -> None:
    prev_high = ExtremePoint(
        time=datetime(2026, 12, 9, 23, 30, tzinfo=JST),
        kind=ExtremeKind.HIGH,
        tide_cm=180.0,
        estimated=False,
    )
    at = datetime(2026, 12, 10, 1, 0, tzinfo=JST)
    item = score_tide_movement(_inputs(time=at, tide_extremes=(prev_high,)), _spot(), cfg)
    assert item.points == 8
    assert item.value_text == "満潮 12/09 23:30"


def test_tide_movement_empty_extremes_is_not_missing(cfg: ScoringConfig) -> None:
    item = score_tide_movement(_inputs(tide_extremes=()), _spot(), cfg)
    assert item.points == 0
    assert item.missing is False
    assert item.value_text == "満干なし"


def test_tide_movement_missing_without_tide_data(cfg: ScoringConfig) -> None:
    item = score_tide_movement(_inputs(tide_extremes=None), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.TIDE_MOVEMENT)


def test_tide_movement_uses_configured_window(cfg: ScoringConfig) -> None:
    custom = cfg.model_copy(
        update={"tide_movement": cfg.tide_movement.model_copy(update={"window_minutes": 90})}
    )
    item = score_tide_movement(_inputs(tide_extremes=(_extreme(5, 30),)), _spot(), custom)
    assert item.points == 8  # 07:00 の 90 分前
    assert item.explanation == "満潮 05:30 の前後 90 分"
    item = score_tide_movement(_inputs(tide_extremes=(_extreme(5, 29),)), _spot(), custom)
    assert item.points == 0


# --- 潮回り（5.9） -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("phase", "points", "name"),
    [
        (TidePhase.SPRING, 5, "大潮"),
        (TidePhase.MIDDLE, 3, "中潮"),
        (TidePhase.NEAP, 0, "小潮"),
        (TidePhase.LONG, -3, "長潮"),
        (TidePhase.YOUNG, -2, "若潮"),
    ],
)
def test_tide_phase_points(cfg: ScoringConfig, phase: TidePhase, points: int, name: str) -> None:
    item = score_tide_phase(_inputs(tide_phase=phase), _spot(), cfg)
    assert item.key is ScoreItemKey.TIDE_PHASE
    assert item.points == points
    assert item.value_text == name
    assert item.explanation == name
    assert item.missing is False


def test_tide_phase_missing(cfg: ScoringConfig) -> None:
    item = score_tide_phase(_inputs(tide_phase=None), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.TIDE_PHASE)


# --- まずめ（5.10） ----------------------------------------------------------------

SUNRISE = datetime(2026, 12, 10, 6, 31, tzinfo=JST)
SUNSET = datetime(2026, 12, 10, 16, 40, tzinfo=JST)


@pytest.mark.parametrize(
    ("at", "points", "explanation"),
    [
        (SUNRISE, 10, "朝まずめ（日の出 06:31）"),
        (SUNRISE - timedelta(minutes=60), 10, "朝まずめ（日の出 06:31）"),
        (SUNRISE + timedelta(minutes=60), 10, "朝まずめ（日の出 06:31）"),
        (SUNRISE + timedelta(minutes=61), 0, "まずめの時間外"),
        (SUNSET - timedelta(minutes=60), 10, "夕まずめ（日の入り 16:40）"),
        (SUNSET + timedelta(minutes=60), 10, "夕まずめ（日の入り 16:40）"),
        (SUNSET - timedelta(minutes=61), 0, "まずめの時間外"),
        (datetime(2026, 12, 10, 12, 0, tzinfo=JST), 0, "まずめの時間外"),
    ],
)
def test_mazume_windows(cfg: ScoringConfig, at: datetime, points: int, explanation: str) -> None:
    item = score_mazume(_inputs(time=at, sunrise=SUNRISE, sunset=SUNSET), _spot(), cfg)
    assert item.key is ScoreItemKey.MAZUME
    assert item.label_ja == "まずめ"
    assert item.points == points
    assert item.explanation == explanation
    assert item.value_text == "日の出 06:31・日の入り 16:40"
    assert item.missing is False


def test_mazume_with_only_sunset(cfg: ScoringConfig) -> None:
    at = SUNSET + timedelta(minutes=30)
    item = score_mazume(_inputs(time=at, sunrise=None, sunset=SUNSET), _spot(), cfg)
    assert item.points == 10
    assert item.value_text == "日の入り 16:40"
    assert item.missing is False


def test_mazume_missing_without_sun_times(cfg: ScoringConfig) -> None:
    item = score_mazume(_inputs(sunrise=None, sunset=None), _spot(), cfg)
    _assert_missing(item, ScoreItemKey.MAZUME)


# --- 1 時刻の集計（5.1, 6.2, 6.4, 7.2, 7.3） ----------------------------------------


def _full_inputs(**overrides: Any) -> HourInputs:
    """7 項目すべてに値がある入力（07:00、満潮 06:12、大潮、日の出 06:31）。"""
    values: dict[str, Any] = {
        "tide_extremes": (_extreme(6, 12), _extreme(12, 40, ExtremeKind.LOW)),
        "tide_phase": TidePhase.SPRING,
        "sunrise": SUNRISE,
        "sunset": SUNSET,
    }
    values.update(overrides)
    return _inputs(**values)


def test_score_hour_sums_base_and_items(cfg: ScoringConfig) -> None:
    # 風速 3.0 → +5、南風・海側南 → 向かい風 −10（堤防 ×1）、波 0.3 → +10、降水 0 → 0、
    # 満潮 06:12 → +8、大潮 → +5、朝まずめ → +10。50 + 28 = 78
    result = score_hour(_full_inputs(), _spot(), cfg)
    assert isinstance(result, HourScore)
    assert [i.key for i in result.items] == list(ScoreItemKey)
    assert [i.points for i in result.items] == [5, -10, 10, 0, 8, 5, 10]
    assert result.base_points == 50
    assert result.raw_total == 78
    assert result.score == 78
    assert result.clamped is False
    assert result.has_missing is False


def test_score_hour_top_plus_and_minus_prefer_declared_order_on_ties(cfg: ScoringConfig) -> None:
    result = score_hour(_full_inputs(), _spot(), cfg)
    # +10 が 波高 と まずめ で同点 → 宣言順で先の波高
    assert result.top_plus is not None
    assert result.top_plus.key is ScoreItemKey.WAVE
    assert result.top_minus is not None
    assert result.top_minus.key is ScoreItemKey.WIND_RELATION


def test_score_hour_tied_minus_prefers_declared_order(cfg: ScoringConfig) -> None:
    # 風速 7.0 → −10、向かい風 −10 で同点 → 宣言順で先の風速
    result = score_hour(_full_inputs(wind_speed_ms=7.0), _spot(), cfg)
    assert result.top_minus is not None
    assert result.top_minus.key is ScoreItemKey.WIND_SPEED


def test_score_hour_largest_magnitude_wins(cfg: ScoringConfig) -> None:
    # 風速 9.0 → −25 が向かい風 −10 より大きな減点
    result = score_hour(_full_inputs(wind_speed_ms=9.0), _spot(), cfg)
    assert result.top_minus is not None
    assert result.top_minus.key is ScoreItemKey.WIND_SPEED
    assert result.top_minus.points == -25


def test_score_hour_without_plus_or_minus(cfg: ScoringConfig) -> None:
    # 風速 5.0 → 0、横風 → 0、波なし（欠損）、降水 0 → 0、潮・まずめは欠損
    inputs = _inputs(wind_speed_ms=5.0, wind_direction_deg=90.0, wave_height_m=None)
    result = score_hour(inputs, _spot(), cfg)
    assert result.top_plus is None
    assert result.top_minus is None
    assert result.raw_total == 50
    assert result.score == 50


def test_score_hour_clamps_above_100(cfg: ScoringConfig) -> None:
    custom = cfg.model_copy(update={"base_points": 95})
    # 追い風（北風・海側南）+5、ほか 5 + 10 + 0 + 8 + 5 + 10 → 95 + 43 = 138
    result = score_hour(_full_inputs(wind_direction_deg=0.0), _spot(), custom)
    assert result.raw_total == 138
    assert result.score == 100
    assert result.clamped is True


def test_score_hour_clamps_below_0(cfg: ScoringConfig) -> None:
    custom = cfg.model_copy(update={"base_points": 10})
    # 風速 9 → −25、向かい風 −15（磯）、波 2.0 → −30、降水 5 → −20、潮・まずめなし
    inputs = _inputs(wind_speed_ms=9.0, wave_height_m=2.0, precipitation_mm=5.0)
    result = score_hour(inputs, _spot(SpotType.ROCKY), custom)
    assert result.raw_total == 10 - 25 - 15 - 30 - 20
    assert result.score == 0
    assert result.clamped is True


def test_score_hour_exactly_at_bound_is_not_clamped(cfg: ScoringConfig) -> None:
    custom = cfg.model_copy(update={"base_points": 100})
    # 風速 5.0 → 0、横風 → 0、波 0.7 → +5（堤防）、降水 0.5 → −5、潮・まずめなし
    inputs = _inputs(
        wind_speed_ms=5.0, wind_direction_deg=90.0, wave_height_m=0.7, precipitation_mm=0.5
    )
    result = score_hour(inputs, _spot(), custom)
    assert result.raw_total == 100
    assert result.score == 100
    assert result.clamped is False


def test_score_hour_raw_total_matches_base_plus_items(cfg: ScoringConfig) -> None:
    for inputs in (
        _full_inputs(),
        _inputs(),
        _full_inputs(wind_speed_ms=9.0, wave_height_m=None),
    ):
        result = score_hour(inputs, _spot(SpotType.SURF), cfg)
        assert result.raw_total is not None
        assert result.raw_total == result.base_points + sum(i.points for i in result.items)
        assert result.score == min(100, max(0, result.raw_total))


def test_score_hour_partial_missing_sets_flag(cfg: ScoringConfig) -> None:
    result = score_hour(_full_inputs(wave_height_m=None), _spot(), cfg)
    assert result.score is not None
    assert result.has_missing is True
    _assert_missing(result.items[2], ScoreItemKey.WAVE)


def test_score_hour_not_computable_when_wind_wave_precipitation_all_missing(
    cfg: ScoringConfig,
) -> None:
    inputs = _full_inputs(wind_speed_ms=None, wave_height_m=None, precipitation_mm=None)
    result = score_hour(inputs, _spot(), cfg)
    assert result.score is None
    assert result.raw_total is None
    assert result.clamped is False
    assert result.base_points == 50
    assert [i.key for i in result.items] == list(ScoreItemKey)
    for item in result.items:
        _assert_missing(item, item.key)
    assert result.has_missing is True
    assert result.top_plus is None
    assert result.top_minus is None


@pytest.mark.parametrize(
    "missing",
    [
        {"wind_speed_ms": None, "wave_height_m": None},
        {"wind_speed_ms": None, "precipitation_mm": None},
        {"wave_height_m": None, "precipitation_mm": None},
    ],
)
def test_score_hour_computable_with_one_of_three_present(
    cfg: ScoringConfig, missing: dict[str, Any]
) -> None:
    result = score_hour(_full_inputs(**missing), _spot(), cfg)
    assert result.score is not None
    assert result.has_missing is True


def test_score_hour_is_deterministic(cfg: ScoringConfig) -> None:
    inputs = _full_inputs(wind_speed_ms=6.2, wind_direction_deg=200.0, wave_height_m=1.2)
    spot = _spot(SpotType.ROCKY)
    first = score_hour(inputs, spot, cfg)
    assert score_hour(inputs, spot, cfg) == first
    assert score_hour(replace(inputs), spot, cfg) == first
