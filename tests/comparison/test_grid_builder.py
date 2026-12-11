"""GridBuilder（釣り場の行・一覧の表示データの組み立て）の単体テスト。

3.2: セル（列の時刻ごとの条件値・16 方位・風向関係・天気・潮の動き・スコアとスコア帯）、
日別要約（日の出・日の入り・潮回り）、潮位要約（ソース・基準面・代替理由・観測地点・
選択日の満干と推定印）を組み立てる（1.2, 3.1, 3.5, 3.7, 4.1, 4.2, 4.3, 4.6, 6.5）。

3.3: 行の警告（遠方格子点・欠損ソース・古いデータ・代替潮位）、行内の最高スコアの強調、
取得失敗の行、出典の集約、一覧全体（1.1, 6.6, 7.4, 8.1, 8.3, 8.4, 10.1）。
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
from app.comparison.fetcher import FETCH_FAILED_MESSAGE, SpotFetchResult
from app.comparison.grid_builder import (
    build_detail,
    build_failed_row,
    build_grid,
    build_spot_row,
    merge_attributions,
    row_notices,
    score_band,
)
from app.comparison.query import (
    ComparisonQuery,
    ParsedQuery,
    column_hours,
    date_options,
    to_query_string,
)
from app.comparison.view_models import (
    NO_DATA_LABEL,
    CellView,
    DetailView,
    ExtremeView,
    QualityNotice,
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
    assert good.is_best is True  # 行内の最高スコア（86）

    fair = _cell(row, 4).badge
    assert (fair.score, fair.band) == (68, "fair")
    assert fair.is_best is False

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


def test_row_without_quality_issues_has_no_notices(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 気象庁潮位（TIDE の fetched_at は None）・近い格子点・全ソース正常・古いデータなし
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


# --- 行の警告（3.3） -----------------------------------------------------------------


def _kinds(row: SpotRowView) -> list[str]:
    return [n.kind for n in row.notices]


def test_far_grid_notice_shows_distance(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(far_grid_km=8.26), _query(selected), cfg)
    assert row.notices == (
        QualityNotice(
            kind="far_grid",
            message="波の値は約 8.3 km 沖合の予報地点のもの（沖合の状況）",
        ),
    )


def test_near_grid_has_no_far_grid_notice(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(far_grid_km=4.9), _query(selected), cfg)
    assert "far_grid" not in _kinds(row)


def test_missing_source_notice_lists_missing_kinds(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    marine = _row(make_spot(), make_conditions(missing=[SourceKind.MARINE]), _query(selected), cfg)
    assert marine.notices == (
        QualityNotice(kind="missing_source", message="取得できなかったデータ: 波"),
    )

    several = _row(
        make_spot(),
        make_conditions(missing=[SourceKind.TIDE, SourceKind.FORECAST]),
        _query(selected),
        cfg,
    )
    assert several.notices == (
        QualityNotice(
            kind="missing_source",
            message="取得できなかったデータ: 気象（風・降水・天気）、潮汐",
        ),
    )


def test_stale_notice_shows_fetched_at_per_source(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 古いデータの取得時刻は固定時計（12/9 09:00）の 7 時間前 = 12/9 02:00
    one = _row(make_spot(), make_conditions(stale=[SourceKind.FORECAST]), _query(selected), cfg)
    assert one.notices == (
        QualityNotice(kind="stale", message="古いデータを表示中（気象: 12/9 02:00 取得）"),
    )

    both = _row(
        make_spot(),
        make_conditions(stale=[SourceKind.MARINE, SourceKind.FORECAST]),
        _query(selected),
        cfg,
    )
    assert both.notices == (
        QualityNotice(
            kind="stale",
            message="古いデータを表示中（気象: 12/9 02:00 取得、波: 12/9 02:00 取得）",
        ),
    )


def test_stale_notice_for_fallback_tide(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(
        make_spot(),
        make_conditions(tide="fallback", stale=[SourceKind.TIDE]),
        _query(selected),
        cfg,
    )
    assert row.notices[0] == QualityNotice(
        kind="stale", message="古いデータを表示中（潮汐: 12/9 02:00 取得）"
    )


def test_stale_notice_tolerates_unknown_fetched_at(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 上流の既知の不足: 気象庁潮位の TIDE の fetched_at は None。古い扱いでも落ちない
    conditions = make_conditions()
    sources = list(conditions.sources)
    sources[2] = sources[2].model_copy(update={"is_stale": True})
    patched = conditions.model_copy(update={"sources": sources})
    assert patched.sources[2].fetched_at is None

    row = _row(make_spot(), patched, _query(selected), cfg)
    assert row.notices == (
        QualityNotice(kind="stale", message="古いデータを表示中（潮汐: 取得時刻不明）"),
    )


def test_tide_fallback_notice_with_datum_and_reason(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    row = _row(make_spot(), make_conditions(tide="fallback"), _query(selected), cfg)
    assert row.notices == (
        QualityNotice(
            kind="tide_fallback",
            message="潮位は代替値（平均海面基準）: 近くに潮位表の観測地点がありません",
        ),
    )

    other = _row(
        make_spot(),
        make_conditions(tide="fallback", fallback_reason=TideFallbackReason.FETCH_FAILED),
        _query(selected),
        cfg,
    )
    assert other.notices[0].message == "潮位は代替値（平均海面基準）: 潮位表を取得できませんでした"


def test_notices_follow_defined_order(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(
        tide="fallback",
        far_grid_km=9.0,
        missing=[SourceKind.FORECAST],
        stale=[SourceKind.MARINE],
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert _kinds(row) == ["far_grid", "missing_source", "stale", "tide_fallback"]


# --- 最高スコアの強調（3.3） ---------------------------------------------------------


def _best_hours(row: SpotRowView) -> list[int]:
    return [c.hour for c in row.cells if c.badge.is_best]


def test_only_highest_score_cell_is_best(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 既定値では 7 時（朝まずめ・満潮前後）が 86 で最高
    row = _row(make_spot(sea_bearing_deg=180), make_conditions(), _query(selected), cfg)
    scores = [c.badge.score for c in row.cells if c.badge.score is not None]
    assert max(scores) == _cell(row, 7).badge.score
    assert _best_hours(row) == [7]


def test_tied_best_score_highlights_earliest_time(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    # 潮汐なし・日の出入りなし・潮回りなし → 全時刻で同じスコア
    conditions = make_conditions(
        tide="none",
        daily_overrides={selected: {"sunrise": None, "sunset": None, "tide_phase": None}},
    )
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert len({c.badge.score for c in row.cells}) == 1
    assert _best_hours(row) == [4]

    # 列の並びが時刻順でなくても、同点は早い時刻を強調する
    shuffled = _row(make_spot(), conditions, _query(selected), cfg, columns=(19, 10, 7))
    assert _best_hours(shuffled) == [7]


def test_best_ignores_unscorable_cells(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    blank = {
        "wind_speed_ms": None,
        "wind_direction_deg": None,
        "precipitation_mm": None,
        "wave_height_m": None,
    }
    conditions = make_conditions(hourly_overrides={_at(selected, 7): blank})
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert _cell(row, 7).badge.score is None
    assert _cell(row, 7).badge.is_best is False
    assert len(_best_hours(row)) == 1


def test_no_best_when_all_cells_unscorable(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(missing=[SourceKind.FORECAST, SourceKind.MARINE])
    row = _row(make_spot(), conditions, _query(selected), cfg)
    assert all(c.badge.score is None for c in row.cells)
    assert _best_hours(row) == []


# --- 失敗行（3.3） -------------------------------------------------------------------


def test_failed_row_shows_only_message(make_spot: MakeSpot) -> None:
    spot = make_spot(name="失敗する釣り場", spot_type=SpotType.SURF)
    row = build_failed_row(spot, FETCH_FAILED_MESSAGE)
    assert row == SpotRowView(
        spot_id=spot.id,
        name="失敗する釣り場",
        type_label="サーフ",
        failed=True,
        failure_message=FETCH_FAILED_MESSAGE,
        day=None,
        tide=None,
        notices=(),
        cells=(),
    )


# --- 出典の集約（3.3） ---------------------------------------------------------------


def test_merge_attributions_dedupes_and_orders(make_conditions: MakeConditions) -> None:
    # 片方は代替潮位（Open-Meteo のみ）、片方は気象庁潮位（Open-Meteo + 気象庁）
    fallback = make_conditions(tide="fallback")
    jma = make_conditions(tide="jma")
    merged = merge_attributions([fallback, jma])
    assert [a.provider for a in merged] == ["open_meteo", "jma"]
    assert merged == (fallback.attributions[0], jma.attributions[1])

    # 入力順が逆でも Open-Meteo → 気象庁の順
    assert merge_attributions([jma, fallback]) == merged

    # 気象庁を使う釣り場がなければ Open-Meteo だけ
    only_om = merge_attributions([fallback, make_conditions(tide="none")])
    assert [a.provider for a in only_om] == ["open_meteo"]


def test_merge_attributions_empty() -> None:
    assert merge_attributions([]) == ()


# --- 一覧全体（3.3） -----------------------------------------------------------------


def _parsed(query: ComparisonQuery, invalid: tuple[str, ...] = ()) -> ParsedQuery:
    return ParsedQuery(query=query, invalid_fields=invalid)  # type: ignore[arg-type]


def test_build_grid_assembles_rows_in_result_order(
    make_spot: MakeSpot,
    make_conditions: MakeConditions,
    selected: date,
    today: date,
    cfg: ComparisonConfig,
    fixed_now: datetime,
) -> None:
    a = make_spot(name="B 堤防")
    b = make_spot(name="A 磯", spot_type=SpotType.ROCKY)
    c = make_spot(name="C サーフ")
    results = [
        SpotFetchResult(spot=a, conditions=make_conditions(tide="fallback"), error_message=None),
        SpotFetchResult(spot=b, conditions=None, error_message=FETCH_FAILED_MESSAGE),
        SpotFetchResult(spot=c, conditions=make_conditions(tide="jma"), error_message=None),
    ]
    parsed = _parsed(_query(selected), ("step",))
    grid = build_grid(parsed, today, results, 2, cfg, fixed_now)

    assert grid.query == parsed.query
    assert grid.query_string == to_query_string(parsed.query)
    assert grid.date_options == date_options(today)
    assert grid.columns == (4, 7, 10, 13, 16, 19)
    assert grid.hidden_spot_count == 2
    assert grid.invalid_fields == ("step",)
    assert grid.generated_at == fixed_now

    assert [r.spot_id for r in grid.rows] == [a.id, b.id, c.id]
    assert [r.failed for r in grid.rows] == [False, True, False]
    assert grid.rows[1].failure_message == FETCH_FAILED_MESSAGE
    assert grid.rows[1].cells == ()
    assert [len(r.cells) for r in (grid.rows[0], grid.rows[2])] == [6, 6]
    assert _kinds(grid.rows[0]) == ["tide_fallback"]
    assert _best_hours(grid.rows[2]) == [7]

    # 出典は成功した釣り場だけから、Open-Meteo → 気象庁の 2 件
    assert [x.provider for x in grid.attributions] == ["open_meteo", "jma"]


def test_build_grid_all_failed_has_no_attributions(
    make_spot: MakeSpot, selected: date, today: date, cfg: ComparisonConfig, fixed_now: datetime
) -> None:
    results = [
        SpotFetchResult(spot=make_spot(), conditions=None, error_message=FETCH_FAILED_MESSAGE),
        SpotFetchResult(spot=make_spot(), conditions=None, error_message="別のメッセージ"),
    ]
    grid = build_grid(_parsed(_query(selected)), today, results, 0, cfg, fixed_now)
    assert all(r.failed for r in grid.rows)
    assert [r.failure_message for r in grid.rows] == [FETCH_FAILED_MESSAGE, "別のメッセージ"]
    assert grid.attributions == ()


def test_build_grid_without_spots(
    selected: date, today: date, cfg: ComparisonConfig, fixed_now: datetime
) -> None:
    grid = build_grid(_parsed(_query(selected)), today, [], 0, cfg, fixed_now)
    assert grid.rows == ()
    assert grid.attributions == ()
    assert grid.hidden_spot_count == 0
    assert len(grid.date_options) == 4


def test_build_grid_uses_query_columns(
    make_spot: MakeSpot,
    make_conditions: MakeConditions,
    selected: date,
    today: date,
    cfg: ComparisonConfig,
    fixed_now: datetime,
) -> None:
    parsed = _parsed(_query(selected, step=1, range_key="all"))
    results = [SpotFetchResult(spot=make_spot(), conditions=make_conditions(), error_message=None)]
    grid = build_grid(parsed, today, results, 0, cfg, fixed_now)
    assert grid.columns == tuple(range(24))
    assert [c.hour for c in grid.rows[0].cells] == list(range(24))


# --- セル詳細（3.4） -----------------------------------------------------------------


def _detail(
    spot: SpotDTO, conditions: MarineConditions, at: datetime, cfg: ComparisonConfig
) -> DetailView:
    return build_detail(spot, conditions, at, cfg)


def _lines(detail: DetailView) -> dict[str, str]:
    return {line.label: line.value_text for line in detail.conditions}


def _with_base_points(cfg: ComparisonConfig, base: int) -> ComparisonConfig:
    scoring = cfg.scoring.model_copy(update={"base_points": base})
    return cfg.model_copy(update={"scoring": scoring})


_DETAIL_LABELS = [
    "風速",
    "風向",
    "風向と海側の関係",
    "最大瞬間風速",
    "天気",
    "降水量",
    "有義波高",
    "波の周期",
    "波向",
    "うねりの波高",
    "うねりの周期",
    "うねりの波向",
    "潮位",
    "潮の動き",
    "潮回り",
    "日の出",
    "日の入り",
]


def test_detail_lists_all_condition_values_with_units_in_order(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    spot = make_spot(name="城ヶ島 磯", spot_type=SpotType.ROCKY, sea_bearing_deg=180)
    detail = _detail(spot, make_conditions(), _at(selected, 7), cfg)

    assert detail.spot_name == "城ヶ島 磯"
    assert detail.type_label == "磯"
    assert detail.time_label == "12/10（木）07:00"
    assert [line.label for line in detail.conditions] == _DETAIL_LABELS
    lines = _lines(detail)
    assert lines["風速"] == "3.0 m/s"
    assert lines["風向"] == "北"
    assert lines["風向と海側の関係"] == "追い風"
    assert lines["最大瞬間風速"] == "5.0 m/s"
    assert lines["天気"] == "晴れ"
    assert lines["降水量"] == "0.0 mm"
    assert lines["有義波高"] == "0.6 m"
    assert lines["波の周期"] == "6.0 秒"
    assert lines["波向"] == "南"
    assert lines["うねりの波高"] == "0.4 m"
    assert lines["うねりの周期"] == "9.0 秒"
    assert lines["うねりの波向"] == "南"
    # 7 時の潮位 166.67 cm → 167 cm、基準面を併記（4.1）
    assert lines["潮位"] == "167 cm（潮位表基準面）"
    # 満潮 6:20 から 40 分後（満潮付近 30 分の外）→ 下げ
    assert lines["潮の動き"] == "下げ"
    assert lines["潮回り"] == "中潮"
    assert lines["日の出"] == "06:45"
    assert lines["日の入り"] == "16:30"


def test_detail_fallback_tide_shows_msl_datum_and_notice(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(tide="fallback")
    detail = _detail(make_spot(), conditions, _at(selected, 6), cfg)

    lines = _lines(detail)
    assert lines["潮位"] == "180 cm（平均海面）"
    assert lines["潮の動き"] == "満潮付近"
    assert [n.kind for n in detail.notices] == ["tide_fallback"]
    assert "平均海面" in detail.notices[0].message


def test_detail_without_tide_shows_no_data(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    detail = _detail(make_spot(), make_conditions(tide="none"), _at(selected, 7), cfg)
    lines = _lines(detail)
    assert lines["潮位"] == NO_DATA_LABEL
    assert lines["潮の動き"] == NO_DATA_LABEL


def test_detail_missing_values_show_dash_not_zero(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    at = _at(selected, 7)
    conditions = make_conditions(
        missing=[SourceKind.FORECAST],
        hourly_overrides={at: {"swell_wave_period_s": None, "tide_cm": None}},
    )
    lines = _lines(_detail(make_spot(), conditions, at, cfg))

    for label in ("風速", "風向", "風向と海側の関係", "最大瞬間風速", "天気", "降水量"):
        assert lines[label] == "—", label
    assert lines["うねりの周期"] == "—"
    # 潮汐データはあるがその時刻の値が欠けている → 「—」（基準面は付けない）
    assert lines["潮位"] == "—"
    assert lines["有義波高"] == "0.6 m"


def test_detail_score_breakdown_matches_raw_total(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    at = _at(selected, 7)
    detail = _detail(make_spot(), make_conditions(), at, cfg)
    score = detail.score

    assert len(score.items) == 7
    assert score.base_points == cfg.scoring.base_points
    assert score.raw_total == score.base_points + sum(i.points for i in score.items)
    assert score.clamped is False
    assert score.score == score.raw_total
    assert detail.band == score_band(score.score, cfg.display)
    # 一覧のセルと同じスコア
    row = _row(make_spot(), make_conditions(), _query(selected), cfg)
    assert _cell(row, 7).badge.score == score.score


def test_detail_reports_clamped_total(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    detail = _detail(make_spot(), make_conditions(), _at(selected, 7), _with_base_points(cfg, 100))
    score = detail.score
    assert score.raw_total is not None
    assert score.raw_total == 100 + sum(i.points for i in score.items)
    assert score.raw_total > 100
    assert score.score == 100
    assert score.clamped is True


def test_detail_not_computable(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    detail = _detail(
        make_spot(),
        make_conditions(missing=[SourceKind.FORECAST, SourceKind.MARINE]),
        _at(selected, 7),
        cfg,
    )
    assert detail.score.score is None
    assert detail.band == "none"
    assert len(detail.score.items) == 7
    assert detail.score.has_missing is True
    assert "missing_source" in [n.kind for n in detail.notices]
    lines = _lines(detail)
    assert lines["風速"] == "—"
    assert lines["有義波高"] == "—"


def test_detail_carries_row_notices(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    conditions = make_conditions(far_grid_km=12.3, stale=[SourceKind.FORECAST], tide="fallback")
    detail = _detail(make_spot(), conditions, _at(selected, 7), cfg)
    assert detail.notices == row_notices(conditions)
    assert [n.kind for n in detail.notices] == ["far_grid", "stale", "tide_fallback"]


def test_detail_fetched_at_label_for_forecast_and_marine(
    make_spot: MakeSpot, make_conditions: MakeConditions, selected: date, cfg: ComparisonConfig
) -> None:
    at = _at(selected, 7)
    fresh = _detail(make_spot(), make_conditions(), at, cfg)
    assert fresh.fetched_at_label == "気象: 12/9 08:55 取得、波: 12/9 08:55 取得"

    stale = _detail(make_spot(), make_conditions(stale=[SourceKind.FORECAST]), at, cfg)
    assert stale.fetched_at_label == "気象: 12/9 02:00 取得、波: 12/9 08:55 取得"

    # 欠損のソースは取得時刻を示さない
    no_marine = _detail(make_spot(), make_conditions(missing=[SourceKind.MARINE]), at, cfg)
    assert no_marine.fetched_at_label == "気象: 12/9 08:55 取得"

    neither = _detail(
        make_spot(), make_conditions(missing=[SourceKind.FORECAST, SourceKind.MARINE]), at, cfg
    )
    assert neither.fetched_at_label is None
