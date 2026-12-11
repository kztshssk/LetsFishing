"""条件データの公開 DTO・列挙・入力エラー（下流 spot-comparison が依存する唯一の結果形式）。

- すべての DTO は Pydantic v2 の不変モデル（``frozen=True``）
- 数値フィールドは単位を名前に含め、欠損は ``None``（0・9999・999 を欠損の代わりに使わない）
- ``datetime`` はすべて ``app.core.time.JST``（Asia/Tokyo）付き。naive な値は検証で拒否し、
  他のタイムゾーンの aware な値は Asia/Tokyo に変換する。JSON 化
  （``model_dump(mode="json")``）では ``+09:00`` 付きの ISO 8601 になる
- 列挙値は英語識別子。日本語表示は ``*_LABELS_JA`` 表で提供する
- 互換性: フィールド追加は ``SCHEMA_VERSION`` のマイナー版（"1.1"）、削除・意味変更は
  メジャー版（"2.0"）を上げる

本モジュールは ``app.core.time`` 以外のアプリ内モジュールをインポートしない。
"""

from collections.abc import Mapping
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.core.time import JST, ensure_aware

SCHEMA_VERSION: Final[str] = "1.0"
TIMEZONE_NAME: Final[Literal["Asia/Tokyo"]] = "Asia/Tokyo"


def _to_jst(value: datetime) -> datetime:
    """naive な時刻を拒否し、aware な時刻を Asia/Tokyo に揃える。"""
    return ensure_aware(value).astimezone(JST)


JstDateTime = Annotated[datetime, AfterValidator(_to_jst)]
"""Asia/Tokyo の aware な時刻（naive は検証エラー）。"""


# --- 列挙と日本語ラベル -------------------------------------------------------


class TidePhase(StrEnum):
    """潮回り。"""

    SPRING = "spring"  # 大潮
    MIDDLE = "middle"  # 中潮
    NEAP = "neap"  # 小潮
    LONG = "long"  # 長潮
    YOUNG = "young"  # 若潮


TIDE_PHASE_LABELS_JA: Final[Mapping[TidePhase, str]] = MappingProxyType(
    {
        TidePhase.SPRING: "大潮",
        TidePhase.MIDDLE: "中潮",
        TidePhase.NEAP: "小潮",
        TidePhase.LONG: "長潮",
        TidePhase.YOUNG: "若潮",
    }
)


class SourceKind(StrEnum):
    """取得ソースの種別。"""

    FORECAST = "forecast"  # Open-Meteo Forecast（風・降水・天気）
    MARINE = "marine"  # Open-Meteo Marine（波・うねり）
    TIDE = "tide"  # 潮汐（気象庁 or フォールバック）


class SourceState(StrEnum):
    """ソースの取得状態。"""

    OK = "ok"
    MISSING = "missing"
    FALLBACK = "fallback"  # TIDE のみで使う


class TideSource(StrEnum):
    """潮位の出どころ。"""

    JMA = "jma"
    OPEN_METEO = "open_meteo"


class TideDatum(StrEnum):
    """潮位の基準面。"""

    JMA_TIDE_TABLE_DATUM = "jma_tide_table_datum"  # 潮位表基準面
    MSL = "msl"  # 平均海面


TIDE_DATUM_LABELS_JA: Final[Mapping[TideDatum, str]] = MappingProxyType(
    {
        TideDatum.JMA_TIDE_TABLE_DATUM: "潮位表基準面",
        TideDatum.MSL: "平均海面",
    }
)


class StationSelection(StrEnum):
    """潮位観測地点の選択方法。"""

    OVERRIDE = "override"
    NEAREST = "nearest"


class TideFallbackReason(StrEnum):
    """気象庁の潮位を使わなかった理由。"""

    NO_STATION_IN_RANGE = "no_station_in_range"
    STATION_NOT_PUBLISHED = "station_not_published"
    FETCH_FAILED = "fetch_failed"
    INVALID_FORMAT = "invalid_format"
    DATES_NOT_COVERED = "dates_not_covered"


# --- DTO ------------------------------------------------------------------------


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class ConditionsQuery(_FrozenModel):
    """要求値のエコー。"""

    lat: float
    lon: float
    start_date: date
    end_date: date
    tide_station_code: str | None


class HourlyConditions(_FrozenModel):
    """1 時間ごとの条件。"""

    time: JstDateTime  # Asia/Tokyo aware、毎正時（0〜23 時）
    wind_speed_ms: float | None  # 10 m 高度の風速 m/s
    wind_direction_deg: float | None  # 風が吹いてくる方位 0〜360 度（北=0、時計回り）
    wind_gust_ms: float | None  # 最大瞬間風速 m/s
    precipitation_mm: float | None  # その時刻までの 1 時間降水量 mm
    weather_code: int | None  # WMO 天気コード
    wave_height_m: float | None  # 有義波高 m
    wave_direction_deg: float | None  # 波が来る方位 度
    wave_period_s: float | None  # 平均波周期 秒
    swell_wave_height_m: float | None
    swell_wave_direction_deg: float | None
    swell_wave_period_s: float | None
    tide_cm: float | None  # 潮位 cm。基準面は MarineConditions.tide.datum


class TideExtreme(_FrozenModel):
    """満潮・干潮の 1 回分。"""

    time: JstDateTime
    tide_cm: float  # 基準面は MarineConditions.tide.datum
    estimated: bool  # True: フォールバック系列から推定（1 時間分解能）


class DailyConditions(_FrozenModel):
    """1 日ごとの条件。"""

    date: date
    sunrise: JstDateTime | None
    sunset: JstDateTime | None
    moon_age_days: float | None  # JST 正午の月齢（小数第 1 位に丸め）
    tide_phase: TidePhase | None
    high_tides: list[TideExtreme]  # 時刻昇順、最大 4。潮汐欠損時は空
    low_tides: list[TideExtreme]  # 同上


class MarineGridPoint(_FrozenModel):
    """海洋予報が実際に使った格子点。"""

    lat: float
    lon: float
    distance_km: float  # 要求座標（丸め前）からの距離
    is_far: bool  # distance_km >= far_threshold_km
    far_threshold_km: float


class TideStationRef(_FrozenModel):
    """潮位観測地点の参照。"""

    code: str
    name: str | None  # 上書きコードがマスタにない場合 None
    lat: float | None
    lon: float | None
    distance_km: float | None
    selection: StationSelection


class TideInfo(_FrozenModel):
    """潮汐データの出どころと基準面。"""

    source: TideSource | None  # None = 潮汐データなし
    datum: TideDatum | None
    datum_label_ja: str | None  # "潮位表基準面" / "平均海面"
    station: TideStationRef | None  # 解決できた地点（フォールバック時も参考として残す）
    fallback_reason: TideFallbackReason | None  # source が JMA 以外のとき設定


class SourceStatus(_FrozenModel):
    """ソースごとの取得状態。"""

    source: SourceKind
    state: SourceState
    fetched_at: JstDateTime | None  # 外部から取得した時刻（Asia/Tokyo aware）
    is_stale: bool  # TTL 切れの保存値を使った
    message: str | None  # 失敗・フォールバック理由の短文


class Attribution(_FrozenModel):
    """出典情報。"""

    provider: Literal["open_meteo", "jma"]
    text: str
    url: str
    license: str | None


class MarineConditions(_FrozenModel):
    """条件データの結果全体（1 要求 = 1 集約）。"""

    schema_version: str  # SCHEMA_VERSION
    query: ConditionsQuery
    generated_at: JstDateTime
    timezone: Literal["Asia/Tokyo"]
    hourly: list[HourlyConditions]  # 期間の日数×24、時刻昇順、欠けた時刻も行を持つ
    daily: list[DailyConditions]  # 期間の日数、日付昇順
    marine_grid: MarineGridPoint | None  # Marine 欠損時 None
    tide: TideInfo
    sources: list[SourceStatus]  # FORECAST, MARINE, TIDE の順に常に 3 件
    attributions: list[Attribution]  # 値の作成に使ったソースのみ


# --- 入力エラー -----------------------------------------------------------------

ConditionsQueryErrorCode = Literal[
    "date_out_of_range",
    "invalid_date_order",
    "coordinate_out_of_range",
    "invalid_station_code",
]

_QUERY_ERROR_CODES: Final[frozenset[str]] = frozenset(get_args(ConditionsQueryErrorCode))


class ConditionsQueryError(ValueError):
    """呼び出し元の入力の誤り（期間範囲外・期間順序不正・座標範囲外・地点コード形式不正）。"""

    code: ConditionsQueryErrorCode

    def __init__(self, code: ConditionsQueryErrorCode, message: str) -> None:
        if code not in _QUERY_ERROR_CODES:
            raise ValueError(f"unknown ConditionsQueryError code: {code!r}")
        super().__init__(message)
        self.code = code
