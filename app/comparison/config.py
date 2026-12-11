"""比較機能の採点・表示・取得の設定（ComparisonConfig）。

運用者が編集する TOML ファイルを読み、検証済みの不変設定として提供する（9.1〜9.5）。

- 読み込み元は環境変数 ``LETSFISHING_COMPARISON_CONFIG_PATH`` のファイル、未設定なら同梱の
  ``app/comparison/data/comparison_default.toml``（9.3）
- すべてのモデルは不変で未知のキーを許さない。型は厳密に扱う（文字列の数値や真偽値を
  整数として受け付けない。整数は浮動小数点の項目に使える）
- 不正なときは ``ComparisonConfigError`` を送出し、項目のパス（例:
  ``scoring.wave.rocky.bands.1.upper``）と理由を列挙する（9.4）
- ``get_comparison_config`` はプロセス内で 1 回だけ読み込む。変更は再起動で反映（9.5）

ファイルの読み込みは ``load_comparison_config`` だけが行う。
"""

import functools
import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic_core import PydanticCustomError

from app.conditions.models import TidePhase
from app.spots.models import SpotType

CONFIG_PATH_ENV: Final[str] = "LETSFISHING_COMPARISON_CONFIG_PATH"
DEFAULT_CONFIG_PATH: Final[Path] = (
    Path(__file__).resolve().parent / "data" / "comparison_default.toml"
)

# モデル検証器が自身より深い項目を指すときに、エラーの ctx に入れる相対パスのキー
_SUBPATH_CTX_KEY: Final[str] = "field_subpath"


class _ConfigModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


def _order_error(subpath: str, message: str) -> PydanticCustomError:
    """モデル検証器から、``subpath`` の項目を指す順序の誤りを作る。"""
    return PydanticCustomError("config_order", message, {_SUBPATH_CTX_KEY: subpath})


# --- 採点 -------------------------------------------------------------------------


class Band(_ConfigModel):
    """帯域表の 1 帯。値が ``upper`` 以下なら ``points``（単位は表ごと: m/s、m、mm）。"""

    upper: float = Field(ge=0, allow_inf_nan=False)
    points: int = Field(ge=-50, le=50)


class BandTable(_ConfigModel):
    """値を帯域で採点する表。``upper`` は厳密に昇順。"""

    bands: tuple[Band, ...] = Field(min_length=1, strict=False)
    above_points: int = Field(ge=-50, le=50)  # 最後の upper を超えたとき

    @model_validator(mode="after")
    def _check_ascending(self) -> Self:
        for index in range(1, len(self.bands)):
            previous, current = self.bands[index - 1], self.bands[index]
            if current.upper <= previous.upper:
                raise _order_error(
                    f"bands.{index}.upper",
                    "昇順になっていません"
                    f"（前の帯の upper {previous.upper} より大きくしてください）",
                )
        return self

    def points_for(self, value: float) -> tuple[int, Band | None]:
        """最初に ``value <= upper`` となる帯の点と帯。なければ ``(above_points, None)``。"""
        for band in self.bands:
            if value <= band.upper:
                return band.points, band
        return self.above_points, None


class WaveTables(_ConfigModel):
    """釣り場の種別ごとの有義波高（m）の帯域表。"""

    breakwater: BandTable
    rocky: BandTable
    surf: BandTable

    def for_type(self, spot_type: SpotType) -> BandTable:
        return {
            SpotType.BREAKWATER: self.breakwater,
            SpotType.ROCKY: self.rocky,
            SpotType.SURF: self.surf,
        }[spot_type]


class TypeWeights(_ConfigModel):
    """風向関係の点に掛ける、釣り場の種別ごとの重み。"""

    breakwater: float = Field(ge=0, le=5)
    rocky: float = Field(ge=0, le=5)
    surf: float = Field(ge=0, le=5)

    def for_type(self, spot_type: SpotType) -> float:
        return {
            SpotType.BREAKWATER: self.breakwater,
            SpotType.ROCKY: self.rocky,
            SpotType.SURF: self.surf,
        }[spot_type]


class WindRelationConfig(_ConfigModel):
    """風向と海側の方位の関係（向かい風・追い風・横風）の判定と点。"""

    onshore_max_deg: float = Field(gt=0, lt=90)  # 角度差がこれ以下 → 向かい風
    offshore_min_deg: float = Field(gt=90, lt=180)  # 角度差がこれ以上 → 追い風
    min_wind_ms: float = Field(ge=0, le=10)  # これ未満は点を付けない
    onshore_points: int = Field(ge=-50, le=0)
    offshore_points: int = Field(ge=0, le=50)
    type_weights: TypeWeights


class WindowBonus(_ConfigModel):
    """ある時刻の前後（両側）の時間内に付ける点。"""

    window_minutes: int = Field(ge=0, le=360)
    points: int = Field(ge=-50, le=50)


class TidePhasePoints(_ConfigModel):
    """潮回りごとの点。"""

    spring: int = Field(ge=-50, le=50)  # 大潮
    middle: int = Field(ge=-50, le=50)  # 中潮
    neap: int = Field(ge=-50, le=50)  # 小潮
    long: int = Field(ge=-50, le=50)  # 長潮
    young: int = Field(ge=-50, le=50)  # 若潮

    def for_phase(self, phase: TidePhase) -> int:
        return {
            TidePhase.SPRING: self.spring,
            TidePhase.MIDDLE: self.middle,
            TidePhase.NEAP: self.neap,
            TidePhase.LONG: self.long,
            TidePhase.YOUNG: self.young,
        }[phase]


class ScoringConfig(_ConfigModel):
    """採点の設定（9.1）。"""

    base_points: int = Field(ge=0, le=100)
    wind_speed: BandTable  # m/s
    wind_relation: WindRelationConfig
    wave: WaveTables  # m
    precipitation: BandTable  # mm/h
    tide_movement: WindowBonus
    tide_phase: TidePhasePoints
    mazume: WindowBonus


# --- 表示・取得 ---------------------------------------------------------------------


class DisplayConfig(_ConfigModel):
    """表示の設定（1.4, 2.6, 9.2）。"""

    max_spots: int = Field(ge=1, le=50)
    daytime_start_hour: int = Field(ge=0, le=23)
    daytime_end_hour: int = Field(ge=0, le=23)  # start < end、両端を含む
    good_min_score: int = Field(ge=0, le=100)
    fair_min_score: int = Field(ge=0, le=100)  # fair_min_score < good_min_score
    near_extreme_minutes: int = Field(ge=0, le=180)  # 「満潮付近 / 干潮付近」と表示する幅

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.daytime_start_hour >= self.daytime_end_hour:
            raise _order_error(
                "daytime_end_hour",
                "daytime_start_hour より大きくしてください",
            )
        if self.fair_min_score >= self.good_min_score:
            raise _order_error(
                "fair_min_score",
                "good_min_score より小さくしてください",
            )
        return self


class FetchConfig(_ConfigModel):
    """条件データの取得の設定（11.2）。"""

    max_concurrent_spots: int = Field(ge=1, le=10)


class ComparisonConfig(_ConfigModel):
    """比較機能の設定ファイル全体。"""

    scoring: ScoringConfig
    display: DisplayConfig
    fetch: FetchConfig


# --- 読み込み -----------------------------------------------------------------------


class ComparisonConfigError(Exception):
    """設定ファイルが読めない・不正なときのエラー。項目のパスと理由を列挙する。"""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        self.path = path
        self.problems = problems
        listing = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"比較機能の設定ファイルが不正です: {path}\n{listing}")


def _format_validation_errors(error: ValidationError) -> tuple[str, ...]:
    problems: list[str] = []
    for item in error.errors(include_url=False):
        parts = [str(part) for part in item["loc"]]
        subpath = (item.get("ctx") or {}).get(_SUBPATH_CTX_KEY)
        if subpath:
            parts.append(str(subpath))
        field_path = ".".join(parts) or "(root)"
        problem = f"{field_path}: {item['msg']}"
        if problem not in problems:
            problems.append(problem)
    return tuple(problems)


def load_comparison_config(path: Path) -> ComparisonConfig:
    """``path`` の TOML を読み、検証済みの設定を返す。

    ファイルなし・読み込み失敗・TOML の構文エラー・検証エラーは ``ComparisonConfigError``。
    """
    try:
        with path.open("rb") as file:
            raw: dict[str, Any] = tomllib.load(file)
    except FileNotFoundError:
        raise ComparisonConfigError(path, ("ファイルが見つかりません",)) from None
    except tomllib.TOMLDecodeError as exc:
        # メッセージに行・列（"at line X, column Y"）が含まれる
        raise ComparisonConfigError(path, (f"TOML の構文エラー: {exc}",)) from exc
    except UnicodeDecodeError as exc:
        raise ComparisonConfigError(path, (f"UTF-8 として読めません: {exc}",)) from exc
    except OSError as exc:
        raise ComparisonConfigError(path, (f"ファイルを読み込めません: {exc}",)) from exc
    try:
        return ComparisonConfig.model_validate(raw)
    except ValidationError as exc:
        raise ComparisonConfigError(path, _format_validation_errors(exc)) from exc


def resolve_config_path(env: Mapping[str, str]) -> Path:
    """環境変数で指定されたパス、なければ同梱の既定ファイルのパス。"""
    configured = env.get(CONFIG_PATH_ENV, "").strip()
    return Path(configured) if configured else DEFAULT_CONFIG_PATH


@functools.cache
def get_comparison_config() -> ComparisonConfig:
    """FastAPI 依存。``os.environ`` から読み込み元を決め、プロセス内で 1 回だけ読み込む。

    読み込みに失敗したときはキャッシュされず、``ComparisonConfigError`` を送出する。
    """
    return load_comparison_config(resolve_config_path(os.environ))
