"""GridBuilder（釣り場の行の表示データの組み立て）の単体テスト。

3.2: セル（列の時刻ごとの条件値・16 方位・風向関係・天気・潮の動き・スコアとスコア帯）、
日別要約（日の出・日の入り・潮回り）、潮位要約（ソース・基準面・代替理由・観測地点・
選択日の満干と推定印）を組み立てる（1.2, 3.1, 3.5, 3.7, 4.1, 4.2, 4.3, 4.6, 6.5）。
"""

from collections.abc import Callable
from dataclasses import FrozenInstanceError
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest

from app.comparison.config import (
    DEFAULT_CONFIG_PATH,
    ComparisonConfig,
    DisplayConfig,
    load_comparison_config,
)
from app.comparison.grid_builder import build_spot_row, score_band
from app.comparison.query import ComparisonQuery, column_hours
from app.comparison.view_models import (
    NO_DATA_LABEL,
    CellView,
    ExtremeView,
    SpotRowView,
)
from app.conditions.models import MarineConditions, SourceKind, TideFallbackReason
from app.core.time import JST
from app.spots.models import SpotDTO, SpotType

MakeSpot = Callable[..., SpotDTO]
MakeConditions = Callable[..., MarineConditions]


@pytest.fixture(scope="module")
def cfg() -> ComparisonConfig:
    """同梱の既定設定（good 70 / fair 40、満潮・干潮付近 30 分など）。"""
    return load_comparison_config(DEFAULT_CONFIG_PATH)


@pytest.fixture
def selected(today: date) -> date:
    """選択日（既定の翌日。conftest の潮回りは 2 日目が中潮）。"""
    return today + timedelta(days=1)


def _query(day: date, *, step: int = 3, range_key: str = "day") -> ComparisonQuery:
    return ComparisonQuery(date=day, step=step, range=range_key)  # type: ignore[arg-type]


def _at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=JST)


def _row(
    spot: SpotDTO,
    conditions: MarineConditions,
    query: ComparisonQuery,
    cfg: ComparisonConfig,
    columns: tuple[int, ...] | None = None,
) -> SpotRowView:
    cols = columns if columns is not None else column_hours(query, cfg.display)
    return build_spot_row(spot, conditions, query, cols, cfg)


def _cell(row: SpotRowView, hour: int) -> CellView:
    return next(c for c in row.cells if c.hour == hour)


def _with_near_minutes(cfg: ComparisonConfig, minutes: int) -> ComparisonConfig:
    display = cfg.display.model_copy(update={"near_extreme_minutes": minutes})
    return cfg.model_copy(update={"display": display})


# --- 行の基本 ------------------------------------------------------------------------


def test_row_has_spot_identity_and_type_label(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    spot = make_spot(name="城ヶ島 磯", spot_type=SpotType.ROCKY)
    row = _row(spot, make_conditions(), _query(selected), cfg)

    assert row.spot_id == spot.id
    assert row.name == "城ヶ島 磯"
    assert row.type_label == "磯"
    assert row.failed is False
    assert row.failure_message is None


def test_cells_follow_columns_in_count_and_order(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    spot = make_spot()
    conditions = make_conditions()

    day_row = _row(spot, conditions, _query(selected), cfg)
    assert [c.hour for c in day_row.cells] == [4, 7, 10, 13, 16, 19]

    all_row = _row(spot, conditions, _query(selected, step=1, range_key="all"), cfg)
    assert [c.hour for c in all_row.cells] == list(range(24))

    custom = _row(spot, conditions, _query(selected), cfg, columns=(19, 5, 12))
    assert [c.hour for c in custom.cells] == [19, 5, 12]


def test_view_models_are_immutable(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(), _query(selected), cfg)
    with pytest.raises(FrozenInstanceError):
        row.name = "x"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        row.cells[0].badge.score = 1  # type: ignore[misc]
    assert isinstance(row.cells, tuple)


# --- セル ----------------------------------------------------------------------------


def test_cell_carries_hourly_values_and_labels(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 北から 3.0 m/s の風、海側は南（180°）→ 追い風。天気コード 1 → 晴れ
    spot = make_spot(sea_bearing_deg=180)
    conditions = make_conditions(
        hourly_overrides={_at(selected, 7): {"wind_speed_ms": 4.4, "wind_gust_ms": 7.1}}
    )
    cell = _cell(_row(spot, conditions, _query(selected), cfg), 7)

    assert cell.wind_speed_ms == 4.4
    assert cell.wind_gust_ms == 7.1
    assert cell.wind_direction_label == "北"
    assert cell.wind_relation_label == "追い風"
    assert cell.weather_label == "晴れ"
    assert cell.precipitation_mm == 0.0
    assert cell.wave_height_m == 0.6


def test_cell_wind_relation_uses_spot_sea_bearing(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        hourly_overrides={
            _at(selected, 4): {"wind_direction_deg": 180.0},  # 海側から → 向かい風
            _at(selected, 7): {"wind_direction_deg": 90.0},  # 東から → 横風
            _at(selected, 10): {"wind_direction_deg": 200.0, "wind_speed_ms": 1.0},
        }
    )
    row = _row(make_spot(sea_bearing_deg=180), conditions, _query(selected), cfg)

    assert _cell(row, 4).wind_relation_label == "向かい風"
    assert _cell(row, 4).wind_direction_label == "南"
    assert _cell(row, 7).wind_relation_label == "横風"
    assert _cell(row, 7).wind_direction_label == "東"
    # 微風でも風向関係の判定は示す（点は付けない）
    assert _cell(row, 10).wind_relation_label == "向かい風"
    assert _cell(row, 10).wind_direction_label == "南南西"


def test_unknown_weather_code_shows_number(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(hourly_overrides={_at(selected, 7): {"weather_code": 42}})
    cell = _cell(_row(make_spot(), conditions, _query(selected), cfg), 7)
    assert cell.weather_label == "天気コード 42"


def test_missing_values_stay_missing_not_zero(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        hourly_overrides={
            _at(selected, 7): {
                "wind_speed_ms": None,
                "wind_direction_deg": None,
                "wind_gust_ms": None,
                "weather_code": None,
                "precipitation_mm": None,
                "wave_height_m": None,
            }
        }
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    cell = _cell(row, 7)

    assert cell.wind_speed_ms is None
    assert cell.wind_gust_ms is None
    assert cell.wind_direction_label is None
    assert cell.wind_relation_label is None
    assert cell.weather_label is None
    assert cell.precipitation_mm is None
    assert cell.wave_height_m is None
    # 風速・波高・降水がすべて欠けている → 算出不可
    assert cell.badge.score is None
    assert cell.badge.band == "none"
    assert cell.badge.has_missing is True
    assert cell.badge.top_plus_label is None
    assert cell.badge.top_minus_label is None
    # 他の時刻は通常どおり
    assert _cell(row, 4).badge.score is not None


def test_missing_forecast_source_marks_partial_score(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(missing=[SourceKind.FORECAST])
    cell = _cell(_row(make_spot(), conditions, _query(selected), cfg), 7)

    assert cell.wind_speed_ms is None
    assert cell.wind_direction_label is None
    assert cell.wind_relation_label is None
    assert cell.weather_label is None
    assert cell.wave_height_m == 0.6
    assert cell.badge.score is not None
    assert cell.badge.has_missing is True


def test_missing_hourly_row_yields_empty_cell(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions()
    target = _at(selected, 7)
    trimmed = conditions.model_copy(
        update={"hourly": [h for h in conditions.hourly if h.time != target]}
    )
    row = _row(make_spot(), trimmed, _query(selected), cfg)
    cell = _cell(row, 7)

    assert len(row.cells) == 6
    assert cell.wind_speed_ms is None
    assert cell.wave_height_m is None
    assert cell.badge.score is None
    assert cell.badge.band == "none"


# --- スコアとスコア帯 ----------------------------------------------------------------


def test_cell_scores_and_bands_from_display_thresholds(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 既定値（堤防・海側 180°・北 3.0 m/s・波 0.6 m・降水 0・中潮 +3）:
    # 7 時 = 50 + 風速 5 + 追い風 5 + 波 5 + 降水 0 + 満潮 06:20 の前後 8 + 中潮 3
    #        + 朝まずめ 10 = 86
    # 4 時 = 50 + 5 + 5 + 5 + 0 + 0 + 3 + 0 = 68
    # 10 時（南 9.0 m/s の向かい風）= 50 − 25 − 10 + 5 + 0 + 0 + 3 + 0 = 23
    conditions = make_conditions(
        hourly_overrides={
            _at(selected, 10): {"wind_speed_ms": 9.0, "wind_direction_deg": 180.0},
        }
    )
    row = _row(make_spot(sea_bearing_deg=180), conditions, _query(selected), cfg)

    good = _cell(row, 7).badge
    assert (good.score, good.band, good.has_missing) == (86, "good", False)
    assert good.top_plus_label == "まずめ +10"
    assert good.top_minus_label is None
    assert good.is_best is False  # 最高スコアの強調は 3.3 で付ける

    fair = _cell(row, 4).badge
    assert (fair.score, fair.band) == (68, "fair")

    poor = _cell(row, 10).badge
    assert (poor.score, poor.band) == (23, "poor")
    assert poor.top_plus_label == "波高 +5"
    assert poor.top_minus_label == "風速 −25"


@pytest.mark.parametrize(
    ("score", "band"),
    [(100, "good"), (70, "good"), (69, "fair"), (40, "fair"), (39, "poor"), (0, "poor")],
)
def test_score_band_boundaries(score: int, band: str, cfg: ComparisonConfig) -> None:
    assert score_band(score, cfg.display) == band


def test_score_band_none_and_custom_thresholds(cfg: ComparisonConfig) -> None:
    assert score_band(None, cfg.display) == "none"
    display = DisplayConfig.model_validate(
        {**cfg.display.model_dump(), "good_min_score": 90, "fair_min_score": 60}
    )
    assert score_band(89, display) == "fair"
    assert score_band(90, display) == "good"
    assert score_band(59, display) == "poor"


# --- 潮の動き ------------------------------------------------------------------------


def test_tide_movement_labels_with_jma_tide(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 気象庁の満干: 干潮 00:20 / 12:20、満潮 06:20 / 18:20。付近の幅 30 分
    row = _row(make_spot(), make_conditions(), _query(selected, step=1, range_key="all"), cfg)

    assert _cell(row, 6).tide_movement_label == "満潮付近"
    assert _cell(row, 7).tide_movement_label == "下げ"
    assert _cell(row, 12).tide_movement_label == "干潮付近"
    assert _cell(row, 13).tide_movement_label == "上げ"
    assert _cell(row, 0).tide_movement_label == "干潮付近"


def test_tide_movement_uses_whole_window_across_midnight(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 付近の幅 0 分: 0 時の直前の満干は前日 18:20 の満潮 → 下げ
    narrow = _with_near_minutes(cfg, 0)
    row = _row(make_spot(), make_conditions(), _query(selected, step=1, range_key="all"), narrow)
    assert _cell(row, 0).tide_movement_label == "下げ"
    assert _cell(row, 6).tide_movement_label == "上げ"


def test_tide_movement_with_fallback_tide(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 代替潮位の推定満干は毎正時（満潮 06:00 / 18:00、干潮 00:00 / 12:00）
    row = _row(
        make_spot(),
        make_conditions(tide="fallback"),
        _query(selected, step=1, range_key="all"),
        cfg,
    )
    assert _cell(row, 6).tide_movement_label == "満潮付近"
    assert _cell(row, 9).tide_movement_label == "下げ"
    assert _cell(row, 15).tide_movement_label == "上げ"


def test_no_tide_data_leaves_movement_missing(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(tide="none"), _query(selected), cfg)
    assert all(c.tide_movement_label is None for c in row.cells)
    # 潮の動きは「データなし」として 0 点、一部欠損の印
    assert all(c.badge.has_missing for c in row.cells)


# --- 日別要約 ------------------------------------------------------------------------


def test_day_summary_for_selected_date(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        daily_overrides={
            selected: {
                "sunrise": _at(selected, 6).replace(minute=31),
                "sunset": _at(selected, 16).replace(minute=29),
            }
        }
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert row.day is not None
    assert row.day.sunrise_label == "06:31"
    assert row.day.sunset_label == "16:29"
    assert row.day.tide_phase_label == "中潮"

    # 別の日を選ぶとその日の値（3 日目は小潮）
    other = _row(make_spot(), conditions, _query(selected + timedelta(days=1)), cfg)
    assert other.day is not None
    assert other.day.sunrise_label == "06:45"
    assert other.day.tide_phase_label == "小潮"


def test_day_summary_missing_values(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        daily_overrides={selected: {"sunrise": None, "sunset": None, "tide_phase": None}}
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert row.day is not None
    assert row.day.sunrise_label is None
    assert row.day.sunset_label is None
    assert row.day.tide_phase_label is None


# --- 潮位要約 ------------------------------------------------------------------------


def test_tide_summary_with_jma_tide(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(tide="jma"), _query(selected), cfg)
    tide = row.tide
    assert tide is not None
    assert tide.available is True
    assert tide.status_label is None
    assert tide.source_label == "気象庁潮位表"
    assert tide.datum_label == "潮位表基準面"
    assert tide.is_fallback is False
    assert tide.fallback_reason_label is None
    assert tide.station_label == "東京（TK、自動選択 8.4 km）"
    # 選択日の満干だけ。推定印なし
    assert tide.highs == (
        ExtremeView(time_label="06:20", tide_cm=180, estimated=False),
        ExtremeView(time_label="18:20", tide_cm=175, estimated=False),
    )
    assert tide.lows == (
        ExtremeView(time_label="00:20", tide_cm=20, estimated=False),
        ExtremeView(time_label="12:20", tide_cm=25, estimated=False),
    )


def test_tide_summary_with_station_override(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    spot = make_spot(tide_station_override="ZZ")
    row = _row(spot, make_conditions(tide_station_code="ZZ"), _query(selected), cfg)
    assert row.tide is not None
    assert row.tide.station_label == "ZZ（指定）"


def test_tide_summary_with_fallback_tide(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(tide="fallback"), _query(selected), cfg)
    tide = row.tide
    assert tide is not None
    assert tide.available is True
    assert tide.source_label == "代替値（Open-Meteo 海面高度）"
    assert tide.datum_label == "平均海面"
    assert tide.is_fallback is True
    assert tide.fallback_reason_label == "近くに潮位表の観測地点がありません"
    assert tide.station_label is None
    # 推定の満干には推定印
    assert [(e.time_label, e.estimated) for e in tide.highs] == [("06:00", True), ("18:00", True)]
    assert [(e.time_label, e.estimated) for e in tide.lows] == [("00:00", True), ("12:00", True)]


def test_tide_summary_fallback_keeps_reference_station(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        tide="fallback", fallback_reason=TideFallbackReason.STATION_NOT_PUBLISHED
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert row.tide is not None
    assert row.tide.fallback_reason_label == "観測地点の潮位表が公開されていません"
    assert row.tide.station_label == "東京（TK、自動選択 8.4 km）"


def test_tide_summary_without_tide_data(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(tide="none"), _query(selected), cfg)
    tide = row.tide
    assert tide is not None
    assert tide.available is False
    assert tide.status_label == NO_DATA_LABEL == "データなし"
    assert tide.source_label is None
    assert tide.datum_label is None
    assert tide.is_fallback is False
    assert tide.fallback_reason_label is None
    assert tide.station_label is None
    assert tide.highs == ()
    assert tide.lows == ()


def test_tide_extreme_cm_is_rounded_half_up(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions()
    day = next(d for d in conditions.daily if d.date == selected)
    highs = [
        day.high_tides[0].model_copy(update={"tide_cm": 180.5}),
        day.high_tides[1].model_copy(update={"tide_cm": 174.4}),
    ]
    new_day = day.model_copy(update={"high_tides": highs})
    patched = conditions.model_copy(
        update={"daily": [new_day if d.date == selected else d for d in conditions.daily]}
    )
    row = _row(make_spot(), patched, _query(selected), cfg)
    assert row.tide is not None
    assert [e.tide_cm for e in row.tide.highs] == [181, 174]


def test_row_notices_are_left_for_later_assembly(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 行の警告（遠方格子点・欠損ソース・古いデータ・代替潮位）は 3.3 で付ける
    row = _row(make_spot(), make_conditions(), _query(selected), cfg)
    assert row.notices == ()


def test_build_spot_row_is_deterministic(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    spot = make_spot()
    conditions = make_conditions(tide="fallback", far_grid_km=8.3)
    query = _query(selected, step=1, range_key="all")
    first: Any = _row(spot, conditions, query, cfg)
    second: Any = _row(spot, conditions, query, cfg)
    assert first == second
