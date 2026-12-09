"""釣り場の公開型（他機能へ渡してよい列挙と DTO）。

依存は標準ライブラリと Pydantic のみ。ORM・サービス・他機能を import しない。
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class SpotType(StrEnum):
    """釣り場の種別。値は表示言語に依存しない識別子（7.5）。"""

    BREAKWATER = "breakwater"  # 堤防
    ROCKY = "rocky"  # 磯
    SURF = "surf"  # サーフ

    @property
    def label_ja(self) -> str:
        """日本語の表示ラベル（1.4）。"""
        return _SPOT_TYPE_LABELS_JA[self]


_SPOT_TYPE_LABELS_JA: dict[SpotType, str] = {
    SpotType.BREAKWATER: "堤防",
    SpotType.ROCKY: "磯",
    SpotType.SURF: "サーフ",
}


class SpotDTO(BaseModel):
    """他機能へ提供する釣り場の読み取り専用データ（7.1, 7.7）。

    ``frozen=True`` のため属性の書き換えは ``ValidationError`` になる。
    緯度経度は全プロジェクトで度を前提とし、``lat`` / ``lon`` を単位なしの名前で使う。
    """

    model_config = ConfigDict(frozen=True)

    id: int
    name: str
    lat: float  # 緯度（度、WGS84）
    lon: float  # 経度（度、WGS84）
    spot_type: SpotType
    sea_bearing_deg: int  # 0〜359。岸から海へ向かう方向。北=0、時計回り
    memo: str | None  # 空のメモは None
    is_comparison_target: bool
    # 英大文字・英数字2文字（気象庁潮位表の地点記号）。存在確認はしていない
    tide_station_override: str | None
