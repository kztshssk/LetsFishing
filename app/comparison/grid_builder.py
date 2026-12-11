"""GridBuilder: 上流の DTO・設定・クエリから、画面用の表示データを組み立てる。

- 釣り場の行（``build_spot_row``）: 列の時刻ごとのセル、選択日の日別要約、潮位要約（1.2, 3.1,
  3.5, 3.7, 4.1, 4.2, 4.3, 4.6, 6.5）
- ``MarineConditions.hourly`` を時刻で索引し、列の時刻（選択日の ``hour`` 時、Asia/Tokyo）の行を
  取り出す。行がない・値が ``None`` はそのまま ``None``（3.7）
- 採点の入力（``HourInputs``）の満干は取得窓全体（``extremes_from_daily``）。潮汐データが
  なければ ``None``。遠方格子点のときだけ格子点までの距離を渡す
- 潮の動きの表示は ``classify_tide_movement`` に ``display.near_extreme_minutes`` を渡して判定する
- 潮位要約は 1 釣り場の単一ソース・単一基準面に従う。潮位のグラフや釣り場間の比較用の値は
  作らない（4.4, 4.5）
- 行の警告（``row_notices``）は far_grid → missing_source → stale → tide_fallback の順
  （8.1, 8.3, 8.4, 4.3）。行内の最高スコアのセル 1 つだけを強調する（同点は早い時刻、
  全セル算出不可なら強調なし）（6.6）
- 取得失敗の釣り場は失敗メッセージだけの行（``build_failed_row``）（7.4）
- 一覧（``build_grid``）の行は取得結果と同じ順序（1.1）。出典は成功した釣り場から
  ``provider`` で重複排除し Open-Meteo → 気象庁の順（``merge_attributions``）（10.1）
- セル詳細（``build_detail``）: 選択した時刻の全条件値（単位付き、欠損は「—」、潮位は基準面を
  併記）、採点の内訳（``HourScore``）、スコア帯、行の警告、気象・波の取得時刻（3.6, 4.1, 6.3, 6.4）

I/O・時計を持たない純粋モジュール。
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from typing import Final

from app.comparison.config import ComparisonConfig, DisplayConfig
from app.comparison.fetcher import FETCH_FAILED_MESSAGE, SpotFetchResult
from app.comparison.labels import (
    SOURCE_KIND_LABELS_JA,
    TIDE_FALLBACK_REASON_LABELS_JA,
    TIDE_MOVEMENT_LABELS_JA,
    TIDE_PHASE_LABELS_JA,
    TIDE_SOURCE_LABELS_JA,
    WIND_RELATION_LABELS_JA,
    compass16_ja,
    weather_label,
)
from app.comparison.query import (
    _WEEKDAYS_JA,
    ComparisonQuery,
    ParsedQuery,
    column_hours,
    date_options,
    to_query_string,
)
from app.comparison.scoring import (
    HourInputs,
    HourScore,
    ScoreItem,
    SpotProfile,
    classify_wind_relation,
    round_half_up,
    score_hour,
)
from app.comparison.tide_view import (
    ExtremePoint,
    classify_tide_movement,
    extremes_from_daily,
)
from app.comparison.view_models import (
    NO_DATA_LABEL,
    CellView,
    ConditionLine,
    DaySummaryView,
    DetailView,
    ExtremeView,
    GridView,
    QualityNotice,
    ScoreBadgeView,
    ScoreBand,
    SpotRowView,
    TideSummaryView,
)
from app.conditions.models import (
    Attribution,
    DailyConditions,
    HourlyConditions,
    MarineConditions,
    SourceKind,
    SourceState,
    StationSelection,
    TideExtreme,
    TideInfo,
    TideSource,
)
from app.core.time import JST
from app.spots.models import SpotDTO

# 観測地点の選択方法の表示
_STATION_SELECTION_LABELS_JA: Final[Mapping[StationSelection, str]] = {
    StationSelection.NEAREST: "自動選択",
    StationSelection.OVERRIDE: "指定",
}

# 古いデータの警告で使うソースの短い表示（例: "気象: 12/8 09:10 取得"）
_STALE_SOURCE_LABELS_JA: Final[Mapping[SourceKind, str]] = {
    SourceKind.FORECAST: "気象",
    SourceKind.MARINE: "波",
    SourceKind.TIDE: "潮汐",
}

# 出典の表示順
_ATTRIBUTION_ORDER: Final[tuple[str, ...]] = ("open_meteo", "jma")

# 減点の表示に使う記号（U+2212 MINUS SIGN）
_MINUS_SIGN: Final[str] = "−"

# 詳細で欠けた条件値の表示（3.7）
_MISSING_VALUE_TEXT: Final[str] = "—"

# 詳細の取得時刻に示すソース（気象・波）
_DETAIL_FETCHED_AT_SOURCES: Final[tuple[SourceKind, ...]] = (SourceKind.FORECAST, SourceKind.MARINE)


# --- 共通の書式 --------------------------------------------------------------------


def _clock_label(at: datetime | None) -> str | None:
    """Asia/Tokyo の "HH:MM"。欠損は None。"""
    if at is None:
        return None
    return at.astimezone(JST).strftime("%H:%M")


def _column_time(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=JST)


# --- スコア表示 --------------------------------------------------------------------


def score_band(score: int | None, display: DisplayConfig) -> ScoreBand:
    """スコア帯: ``good_min_score`` 以上 → good、``fair_min_score`` 以上 → fair、それ以外 poor。

    算出不可（None）は none（6.5）。
    """
    if score is None:
        return "none"
    if score >= display.good_min_score:
        return "good"
    if score >= display.fair_min_score:
        return "fair"
    return "poor"


def _points_label(item: ScoreItem | None) -> str | None:
    """主な加点・減点項目の表示（例: "まずめ +10" / "波高 −15"）。"""
    if item is None:
        return None
    if item.points < 0:
        return f"{item.label_ja} {_MINUS_SIGN}{-item.points}"
    return f"{item.label_ja} +{item.points}"


def _badge(score: HourScore, display: DisplayConfig) -> ScoreBadgeView:
    return ScoreBadgeView(
        score=score.score,
        band=score_band(score.score, display),
        has_missing=score.has_missing,
        top_plus_label=_points_label(score.top_plus),
        top_minus_label=_points_label(score.top_minus),
        is_best=False,  # 行内の最高スコアの強調は行の組み立て後に付ける
    )


# --- セル --------------------------------------------------------------------------


def _hour_inputs(
    at: datetime,
    hourly: HourlyConditions | None,
    day: DailyConditions | None,
    conditions: MarineConditions,
    tide_extremes: tuple[ExtremePoint, ...] | None,
) -> HourInputs:
    grid = conditions.marine_grid
    return HourInputs(
        time=at,
        wind_speed_ms=hourly.wind_speed_ms if hourly else None,
        wind_direction_deg=hourly.wind_direction_deg if hourly else None,
        precipitation_mm=hourly.precipitation_mm if hourly else None,
        wave_height_m=hourly.wave_height_m if hourly else None,
        far_grid_distance_km=grid.distance_km if grid is not None and grid.is_far else None,
        tide_extremes=tide_extremes,
        tide_phase=day.tide_phase if day else None,
        sunrise=day.sunrise if day else None,
        sunset=day.sunset if day else None,
    )


def _wind_relation_label(inputs: HourInputs, spot: SpotDTO, cfg: ComparisonConfig) -> str | None:
    """風向と海側の方位の関係の表示。風向が欠けていれば None。"""
    if inputs.wind_direction_deg is None:
        return None
    relation = classify_wind_relation(
        inputs.wind_direction_deg, spot.sea_bearing_deg, cfg.scoring.wind_relation
    )
    return WIND_RELATION_LABELS_JA[relation]


def _tide_movement_label(inputs: HourInputs, cfg: ComparisonConfig) -> str | None:
    """潮の動きの表示。潮汐データがない・満干がなければ None。"""
    if inputs.tide_extremes is None:
        return None
    movement = classify_tide_movement(
        inputs.time, inputs.tide_extremes, cfg.display.near_extreme_minutes
    )
    return TIDE_MOVEMENT_LABELS_JA[movement] if movement is not None else None


def _score(inputs: HourInputs, spot: SpotDTO, cfg: ComparisonConfig) -> HourScore:
    profile = SpotProfile(spot_type=spot.spot_type, sea_bearing_deg=spot.sea_bearing_deg)
    return score_hour(inputs, profile, cfg.scoring)


def _cell(
    hour: int,
    hourly: HourlyConditions | None,
    inputs: HourInputs,
    spot: SpotDTO,
    cfg: ComparisonConfig,
) -> CellView:
    score = _score(inputs, spot, cfg)
    return CellView(
        hour=hour,
        wind_speed_ms=inputs.wind_speed_ms,
        wind_gust_ms=hourly.wind_gust_ms if hourly else None,
        wind_direction_label=compass16_ja(inputs.wind_direction_deg),
        wind_relation_label=_wind_relation_label(inputs, spot, cfg),
        weather_label=weather_label(hourly.weather_code if hourly else None),
        precipitation_mm=inputs.precipitation_mm,
        wave_height_m=inputs.wave_height_m,
        tide_movement_label=_tide_movement_label(inputs, cfg),
        badge=_badge(score, cfg.display),
    )


def _tide_extremes(conditions: MarineConditions) -> tuple[ExtremePoint, ...] | None:
    """採点・潮の動きに使う取得窓全体の満干。潮汐データがなければ None。"""
    if conditions.tide.source is None:
        return None
    return extremes_from_daily(conditions.daily)


def _build_cells(
    spot: SpotDTO,
    conditions: MarineConditions,
    selected: date,
    columns: Sequence[int],
    cfg: ComparisonConfig,
) -> tuple[CellView, ...]:
    hourly_by_time = {row.time: row for row in conditions.hourly}
    daily_by_date = {row.date: row for row in conditions.daily}
    extremes = _tide_extremes(conditions)
    cells: list[CellView] = []
    for hour in columns:
        at = _column_time(selected, hour)
        hourly = hourly_by_time.get(at)
        day = daily_by_date.get(at.date())
        inputs = _hour_inputs(at, hourly, day, conditions, extremes)
        cells.append(_cell(hour, hourly, inputs, spot, cfg))
    return tuple(cells)


# --- 日別要約・潮位要約 ------------------------------------------------------------


def _day_summary(day: DailyConditions | None) -> DaySummaryView:
    if day is None:
        return DaySummaryView(sunrise_label=None, sunset_label=None, tide_phase_label=None)
    return DaySummaryView(
        sunrise_label=_clock_label(day.sunrise),
        sunset_label=_clock_label(day.sunset),
        tide_phase_label=TIDE_PHASE_LABELS_JA[day.tide_phase] if day.tide_phase else None,
    )


def _station_label(tide: TideInfo) -> str | None:
    """観測地点の表示（例: "東京（TK、自動選択 8.4 km）" / "ZZ（指定）"）。"""
    station = tide.station
    if station is None:
        return None
    detail = _STATION_SELECTION_LABELS_JA[station.selection]
    if station.distance_km is not None:
        detail += f" {station.distance_km:.1f} km"
    if station.name:
        return f"{station.name}（{station.code}、{detail}）"
    return f"{station.code}（{detail}）"


def _extreme_views(extremes: Sequence[TideExtreme]) -> tuple[ExtremeView, ...]:
    ordered = sorted(extremes, key=lambda e: e.time)
    return tuple(
        ExtremeView(
            time_label=e.time.astimezone(JST).strftime("%H:%M"),
            tide_cm=round_half_up(e.tide_cm),
            estimated=e.estimated,
        )
        for e in ordered
    )


def _tide_summary(conditions: MarineConditions, day: DailyConditions | None) -> TideSummaryView:
    tide = conditions.tide
    if tide.source is None:
        return TideSummaryView(
            available=False,
            source_label=None,
            datum_label=None,
            is_fallback=False,
            fallback_reason_label=None,
            station_label=None,
            highs=(),
            lows=(),
        )
    is_fallback = tide.source is TideSource.OPEN_METEO
    reason = tide.fallback_reason
    return TideSummaryView(
        available=True,
        source_label=TIDE_SOURCE_LABELS_JA[tide.source],
        datum_label=tide.datum_label_ja,
        is_fallback=is_fallback,
        fallback_reason_label=(
            TIDE_FALLBACK_REASON_LABELS_JA[reason] if is_fallback and reason is not None else None
        ),
        station_label=_station_label(tide),
        highs=_extreme_views(day.high_tides) if day else (),
        lows=_extreme_views(day.low_tides) if day else (),
    )


# --- 行の警告 ----------------------------------------------------------------------


def _fetched_at_label(at: datetime | None) -> str:
    """取得時刻の表示（例: "12/8 09:10"）。上流が時刻を持たなければ「取得時刻不明」。"""
    if at is None:
        return "取得時刻不明"
    local = at.astimezone(JST)
    return f"{local.month}/{local.day} {local:%H:%M} 取得"


def row_notices(conditions: MarineConditions) -> tuple[QualityNotice, ...]:
    """行のデータ品質の警告。順序は far_grid → missing_source → stale → tide_fallback。

    - far_grid: 波の予報地点が遠方警告の対象（距離 km 付き）（8.1）
    - missing_source: 取得状態が欠損のソースの種類（8.3）
    - stale: 保存期限切れの値を使ったソースと取得時刻（8.4）。上流が取得時刻を持たない
      （気象庁潮位の ``fetched_at`` は None）場合は「取得時刻不明」とする
    - tide_fallback: 潮位が代替値であることと基準面・代替理由（4.3）
    """
    notices: list[QualityNotice] = []

    grid = conditions.marine_grid
    if grid is not None and grid.is_far:
        notices.append(
            QualityNotice(
                kind="far_grid",
                message=f"波の値は約 {grid.distance_km:.1f} km 沖合の予報地点のもの（沖合の状況）",
            )
        )

    missing = [s.source for s in conditions.sources if s.state is SourceState.MISSING]
    if missing:
        names = "、".join(SOURCE_KIND_LABELS_JA[kind] for kind in missing)
        notices.append(
            QualityNotice(kind="missing_source", message=f"取得できなかったデータ: {names}")
        )

    stale = [s for s in conditions.sources if s.is_stale and s.state is not SourceState.MISSING]
    if stale:
        parts = "、".join(
            f"{_STALE_SOURCE_LABELS_JA[s.source]}: {_fetched_at_label(s.fetched_at)}" for s in stale
        )
        notices.append(QualityNotice(kind="stale", message=f"古いデータを表示中（{parts}）"))

    tide = conditions.tide
    if tide.source is TideSource.OPEN_METEO:
        message = f"潮位は代替値（{tide.datum_label_ja}基準）"
        if tide.fallback_reason is not None:
            message += f": {TIDE_FALLBACK_REASON_LABELS_JA[tide.fallback_reason]}"
        notices.append(QualityNotice(kind="tide_fallback", message=message))

    return tuple(notices)


# --- 最高スコアの強調 --------------------------------------------------------------


def _mark_best(cells: tuple[CellView, ...]) -> tuple[CellView, ...]:
    """行内でスコアが最も高いセル 1 つだけ ``is_best=True`` にする（6.6）。

    同点は早い時刻を選ぶ。全セルが算出不可なら強調しない。
    """
    scored = [c for c in cells if c.badge.score is not None]
    if not scored:
        return cells
    best = min(scored, key=lambda c: (-(c.badge.score or 0), c.hour))
    return tuple(
        replace(c, badge=replace(c.badge, is_best=True)) if c is best else c for c in cells
    )


# --- 行 ----------------------------------------------------------------------------


def build_spot_row(
    spot: SpotDTO,
    conditions: MarineConditions,
    query: ComparisonQuery,
    columns: Sequence[int],
    cfg: ComparisonConfig,
) -> SpotRowView:
    """1 釣り場の行を組み立てる。``cells`` は ``columns`` と同じ数・順序。"""
    day = next((d for d in conditions.daily if d.date == query.date), None)
    return SpotRowView(
        spot_id=spot.id,
        name=spot.name,
        type_label=spot.spot_type.label_ja,
        failed=False,
        failure_message=None,
        day=_day_summary(day),
        tide=_tide_summary(conditions, day),
        notices=row_notices(conditions),
        cells=_mark_best(_build_cells(spot, conditions, query.date, columns, cfg)),
    )


def build_failed_row(spot: SpotDTO, message: str) -> SpotRowView:
    """取得に失敗した釣り場の行。失敗メッセージだけを持ち、要約・警告・セルは持たない（7.4）。"""
    return SpotRowView(
        spot_id=spot.id,
        name=spot.name,
        type_label=spot.spot_type.label_ja,
        failed=True,
        failure_message=message,
        day=None,
        tide=None,
        notices=(),
        cells=(),
    )


# --- 出典・一覧 --------------------------------------------------------------------


def merge_attributions(conditions_list: Sequence[MarineConditions]) -> tuple[Attribution, ...]:
    """成功した釣り場の出典を ``provider`` で重複排除し、Open-Meteo → 気象庁の順で返す（10.1）。

    同じ ``provider`` の出典は最初に現れたものを使う。条件データがなければ空。
    """
    by_provider: dict[str, Attribution] = {}
    for conditions in conditions_list:
        for attribution in conditions.attributions:
            by_provider.setdefault(attribution.provider, attribution)
    return tuple(by_provider[p] for p in _ATTRIBUTION_ORDER if p in by_provider)


def build_grid(
    parsed: ParsedQuery,
    today: date,
    results: Sequence[SpotFetchResult],
    hidden_spot_count: int,
    cfg: ComparisonConfig,
    now: datetime,
) -> GridView:
    """一覧全体を組み立てる。``rows`` は ``results`` と同じ順序（1.1）。

    取得に失敗した釣り場は失敗行（7.4）にし、出典は成功した釣り場だけから集める（10.1）。
    """
    query = parsed.query
    columns = column_hours(query, cfg.display)
    rows: list[SpotRowView] = []
    succeeded: list[MarineConditions] = []
    for result in results:
        if result.conditions is None:
            rows.append(build_failed_row(result.spot, result.error_message or FETCH_FAILED_MESSAGE))
            continue
        succeeded.append(result.conditions)
        rows.append(build_spot_row(result.spot, result.conditions, query, columns, cfg))
    return GridView(
        query=query,
        query_string=to_query_string(query),
        date_options=date_options(today),
        columns=columns,
        rows=tuple(rows),
        hidden_spot_count=hidden_spot_count,
        invalid_fields=tuple(parsed.invalid_fields),
        attributions=merge_attributions(succeeded),
        generated_at=now,
    )


# --- セル詳細 ----------------------------------------------------------------------


def _number_text(value: float | None, unit: str) -> str:
    """小数第 1 位までの値と単位（例: "3.0 m/s"）。欠損は「—」（3.7）。"""
    if value is None:
        return _MISSING_VALUE_TEXT
    return f"{value:.1f} {unit}"


def _text_or_missing(text: str | None) -> str:
    return _MISSING_VALUE_TEXT if text is None else text


def _detail_time_label(at: datetime) -> str:
    """詳細の時刻の表示（例: "12/9（水）06:00"）。"""
    local = at.astimezone(JST)
    return f"{local.month}/{local.day}（{_WEEKDAYS_JA[local.weekday()]}）{local:%H:%M}"


def _tide_level_text(tide: TideInfo, hourly: HourlyConditions | None) -> str:
    """潮位の値（cm）と基準面（4.1）。潮汐データがなければ「データなし」（4.6）。"""
    if tide.source is None:
        return NO_DATA_LABEL
    tide_cm = hourly.tide_cm if hourly else None
    if tide_cm is None:
        return _MISSING_VALUE_TEXT
    return f"{round_half_up(tide_cm)} cm（{tide.datum_label_ja}）"


def _detail_conditions(
    hourly: HourlyConditions | None,
    day: DailyConditions | None,
    inputs: HourInputs,
    conditions: MarineConditions,
    spot: SpotDTO,
    cfg: ComparisonConfig,
) -> tuple[ConditionLine, ...]:
    """詳細の条件値の一覧。順序は風 → 天気・降水 → 波 → うねり → 潮 → 日別の値。"""

    def value(field: str) -> float | None:
        return getattr(hourly, field) if hourly is not None else None

    has_tide = conditions.tide.source is not None
    movement = _tide_movement_label(inputs, cfg)
    phase = day.tide_phase if day else None
    lines: tuple[tuple[str, str], ...] = (
        ("風速", _number_text(value("wind_speed_ms"), "m/s")),
        ("風向", _text_or_missing(compass16_ja(value("wind_direction_deg")))),
        ("風向と海側の関係", _text_or_missing(_wind_relation_label(inputs, spot, cfg))),
        ("最大瞬間風速", _number_text(value("wind_gust_ms"), "m/s")),
        ("天気", _text_or_missing(weather_label(hourly.weather_code if hourly else None))),
        ("降水量", _number_text(value("precipitation_mm"), "mm")),
        ("有義波高", _number_text(value("wave_height_m"), "m")),
        ("波の周期", _number_text(value("wave_period_s"), "秒")),
        ("波向", _text_or_missing(compass16_ja(value("wave_direction_deg")))),
        ("うねりの波高", _number_text(value("swell_wave_height_m"), "m")),
        ("うねりの周期", _number_text(value("swell_wave_period_s"), "秒")),
        ("うねりの波向", _text_or_missing(compass16_ja(value("swell_wave_direction_deg")))),
        ("潮位", _tide_level_text(conditions.tide, hourly)),
        ("潮の動き", _text_or_missing(movement) if has_tide else NO_DATA_LABEL),
        ("潮回り", _text_or_missing(TIDE_PHASE_LABELS_JA[phase] if phase else None)),
        ("日の出", _text_or_missing(_clock_label(day.sunrise if day else None))),
        ("日の入り", _text_or_missing(_clock_label(day.sunset if day else None))),
    )
    return tuple(ConditionLine(label=label, value_text=text) for label, text in lines)


def _detail_fetched_at_label(conditions: MarineConditions) -> str | None:
    """気象・波の取得時刻（例: "気象: 12/9 08:55 取得、波: 12/9 08:55 取得"）。

    欠損のソースは示さない。どちらも欠損なら None。
    """
    parts = [
        f"{_STALE_SOURCE_LABELS_JA[s.source]}: {_fetched_at_label(s.fetched_at)}"
        for kind in _DETAIL_FETCHED_AT_SOURCES
        for s in conditions.sources
        if s.source is kind and s.state is not SourceState.MISSING
    ]
    return "、".join(parts) if parts else None


def build_detail(
    spot: SpotDTO,
    conditions: MarineConditions,
    at: datetime,
    cfg: ComparisonConfig,
) -> DetailView:
    """1 釣り場・1 時刻のセル詳細を組み立てる（3.6, 4.1, 6.3, 6.4）。

    ``at`` は選択日の毎正時（Asia/Tokyo aware）。採点は一覧のセルと同じ入力で行い、
    ``score`` の内訳 7 件の点と基準点の合計は ``raw_total`` に一致する（範囲に収めたかは
    ``clamped``）。警告は一覧の行と同じ ``row_notices``。
    """
    local = at.astimezone(JST)
    hourly = next((h for h in conditions.hourly if h.time == local), None)
    day = next((d for d in conditions.daily if d.date == local.date()), None)
    inputs = _hour_inputs(local, hourly, day, conditions, _tide_extremes(conditions))
    score = _score(inputs, spot, cfg)
    return DetailView(
        spot_name=spot.name,
        type_label=spot.spot_type.label_ja,
        time_label=_detail_time_label(local),
        conditions=_detail_conditions(hourly, day, inputs, conditions, spot, cfg),
        score=score,
        band=score_band(score.score, cfg.display),
        notices=row_notices(conditions),
        fetched_at_label=_detail_fetched_at_label(conditions),
    )
