"""条件データ機能の設定（環境変数 ``LETSFISHING_CONDITIONS_*`` で上書きできる）。

- core の ``app.core.config.Settings``（接頭辞 ``LETSFISHING_``）とは独立したクラス。
  core 側に本機能の項目を追加しない
- 範囲外の値は生成時（起動時）の検証エラーにする（例: 予報の保存期間 30 分）
- ``load_conditions_settings()`` は呼ぶたびに環境変数を読み直す（キャッシュしない）

本モジュールはアプリ内の他モジュールをインポートしない。
"""

from pathlib import Path
from typing import Final

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PREFIX: Final[str] = "LETSFISHING_CONDITIONS_"

DEFAULT_STATION_MASTER_PATH: Final[Path] = (
    Path(__file__).resolve().parent / "data" / "tide_stations.csv"
)


class ConditionsSettings(BaseSettings):
    """本機能の調整値（TTL・しきい値・取得先 URL・タイムアウトなど）。"""

    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, extra="ignore")

    # 予報（Forecast / Marine）の保存期間（分）。1〜3 時間（要件 7.2）
    forecast_ttl_minutes: int = Field(120, ge=60, le=180)
    # 再取得失敗時に使ってよい保存結果の許容古さ（分）（要件 7.6）
    max_stale_minutes: int = Field(720, ge=0)
    # 潮位表が存在しないことを記録しておく期間（時間）（要件 7.5）
    tide_not_found_ttl_hours: int = Field(24, ge=1)
    # 海洋予報の格子点が遠いと警告する距離（km）（要件 3.3）
    far_grid_threshold_km: float = Field(5.0, gt=0)
    # 潮位観測地点を最寄りとして選ぶ上限距離（km）（要件 4.3）
    station_max_distance_km: float = Field(50.0, gt=0)
    # 外部取得のタイムアウト（秒）。上限 10 秒（要件 8.3）
    http_timeout_s: float = Field(10.0, gt=0, le=10.0)
    # キャッシュキーに使う座標の丸め桁
    cache_coord_decimals: int = Field(2, ge=1, le=4)
    forecast_base_url: str = "https://api.open-meteo.com/v1/forecast"
    marine_base_url: str = "https://marine-api.open-meteo.com/v1/marine"
    jma_tide_base_url: str = "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt"
    station_master_path: Path = DEFAULT_STATION_MASTER_PATH
    user_agent: str = "LetsFishing/0.1 (personal non-commercial)"


def load_conditions_settings() -> ConditionsSettings:
    """環境変数から設定を読み込む。範囲外の値は ``pydantic.ValidationError`` になる。"""
    return ConditionsSettings()
