"""画面用の不変の表示データ（ViewModels）。

テンプレートに渡す値はここで定義する dataclass（``frozen=True``）に限り、テンプレートは
計算しない。欠けた値は ``None`` のまま渡し、「—」への置き換えはテンプレートで行う（3.7）。

- スコア表示（``ScoreBadgeView``）: 数値とスコア帯を併記するための値（6.5）
- セル（``CellView``）: 列の時刻ごとの条件値と表示名（3.1, 3.2）
- 満干（``ExtremeView``）・潮位要約（``TideSummaryView``）: ソース・基準面・代替理由・
  観測地点・推定印（4.1, 4.3, 4.6）。潮位のグラフ用の値は持たない（4.4, 4.5）
- 日別要約（``DaySummaryView``）: 日の出・日の入り・潮回り（3.5）
- 警告（``QualityNotice``）、行（``SpotRowView``）、一覧（``GridView``）、詳細（``DetailView``）

I/O を持たない純粋モジュール。
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from app.comparison.query import ComparisonQuery, DateOption
from app.comparison.scoring import HourScore
from app.conditions.models import Attribution

ScoreBand = Literal["good", "fair", "poor", "none"]
NoticeKind = Literal["far_grid", "missing_source", "stale", "tide_fallback"]

# 潮汐データがない釣り場の潮位・満干の表示（4.6）
NO_DATA_LABEL: Final[str] = "データなし"


@dataclass(frozen=True)
class ScoreBadgeView:
    """セルのスコア表示。"""

    score: int | None  # 0〜100。算出不可は None（7.3）
    band: ScoreBand  # score >= good_min → good、>= fair_min → fair、それ以外 poor、None → none
    has_missing: bool  # 一部の採点項目が「データなし」（7.2）
    top_plus_label: str | None  # 例: "まずめ +10"（6.2）
    top_minus_label: str | None  # 例: "波高 −15"（6.2）
    is_best: bool  # 行内で最高（6.6）


@dataclass(frozen=True)
class CellView:
    """1 釣り場・1 時刻のセル。"""

    hour: int
    wind_speed_ms: float | None
    wind_gust_ms: float | None
    wind_direction_label: str | None  # 16 方位
    wind_relation_label: str | None  # 向かい風 / 追い風 / 横風（風向欠損時 None）
    weather_label: str | None
    precipitation_mm: float | None
    wave_height_m: float | None
    tide_movement_label: str | None  # 上げ / 下げ / 満潮付近 / 干潮付近（潮汐なしは None）
    badge: ScoreBadgeView


@dataclass(frozen=True)
class ExtremeView:
    """満潮・干潮の 1 回分。潮位の値の基準面は行の ``TideSummaryView.datum_label``。"""

    time_label: str  # "06:12"
    tide_cm: int
    estimated: bool  # 推定（代替潮位の 1 時間分解能）（4.3）


@dataclass(frozen=True)
class TideSummaryView:
    """1 釣り場の潮位の要約（単一ソース・単一基準面）。"""

    available: bool  # False → 「データなし」（4.6）
    source_label: str | None  # 気象庁潮位表 / 代替値（Open-Meteo 海面高度）
    datum_label: str | None  # 潮位表基準面 / 平均海面（4.1）
    is_fallback: bool
    fallback_reason_label: str | None  # 4.3
    station_label: str | None  # 例: "東京（TK、自動選択 3.2 km）"
    highs: tuple[ExtremeView, ...]  # 選択日のみ、時刻昇順
    lows: tuple[ExtremeView, ...]

    @property
    def status_label(self) -> str | None:
        """潮汐データがなければ「データなし」、あれば None。"""
        return None if self.available else NO_DATA_LABEL


@dataclass(frozen=True)
class DaySummaryView:
    """選択日の日別要約。"""

    sunrise_label: str | None  # "06:31"
    sunset_label: str | None
    tide_phase_label: str | None  # 大潮 など


@dataclass(frozen=True)
class QualityNotice:
    """行のデータ品質の警告（8.1, 8.3, 8.4, 4.3）。"""

    kind: NoticeKind
    message: str


@dataclass(frozen=True)
class SpotRowView:
    """一覧の 1 釣り場の行。"""

    spot_id: int
    name: str
    type_label: str  # 堤防 / 磯 / サーフ（1.2）
    failed: bool
    failure_message: str | None  # 7.4
    day: DaySummaryView | None  # failed のとき None
    tide: TideSummaryView | None  # failed のとき None
    notices: tuple[QualityNotice, ...]
    cells: tuple[CellView, ...]  # 列の時刻順。failed のとき空


@dataclass(frozen=True)
class GridView:
    """一覧全体。"""

    query: ComparisonQuery
    query_string: str
    date_options: tuple[DateOption, ...]
    columns: tuple[int, ...]
    rows: tuple[SpotRowView, ...]
    hidden_spot_count: int  # 1.4
    invalid_fields: tuple[str, ...]  # 2.9
    attributions: tuple[Attribution, ...]  # 10.1
    generated_at: datetime


@dataclass(frozen=True)
class ConditionLine:
    """詳細の条件値の 1 行。"""

    label: str  # "うねり波高" など
    value_text: str  # 欠損は "—"


@dataclass(frozen=True)
class DetailView:
    """セル詳細。"""

    spot_name: str
    type_label: str
    time_label: str  # "12/9（水）06:00"
    conditions: tuple[ConditionLine, ...]
    score: HourScore
    band: ScoreBand
    notices: tuple[QualityNotice, ...]
    fetched_at_label: str | None  # 気象・波の取得時刻
