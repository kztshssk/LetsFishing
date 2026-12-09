"""釣り場テーブル（``spots``）の ORM マッピング（非公開）。

``app.spots`` の外から import しない。他機能へは ``app.spots.service`` が ``SpotDTO`` を返す。
このモジュールを import すると ``spots`` テーブルが共通 ``Base.metadata`` に登録される
（``app.spots.feature`` が import して ``init_db`` の対象にする）。

緯度経度の CHECK 制約は入力検証と同じ ``app.core.geo`` の定数から生成する二重の防御。
観測地点コードの形式は SQLite の CHECK で正規表現を使えないため入力検証のみで扱う。
"""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, Enum, Float, Integer, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TZDateTime
from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE
from app.spots.models import SpotType

_LAT_MIN, _LAT_MAX = JAPAN_LAT_RANGE
_LON_MIN, _LON_MAX = JAPAN_LON_RANGE


def _spot_type_values(enum_cls: type[SpotType]) -> list[str]:
    """列挙のメンバー名ではなく値文字列（breakwater 等）を保存する。"""
    return [member.value for member in enum_cls]


class SpotRecord(Base):
    """``spots`` テーブル。日時は ``TZDateTime``（UTC で保存、Asia/Tokyo aware で読み出し）。"""

    __tablename__ = "spots"
    __table_args__ = (
        CheckConstraint(f"lat >= {_LAT_MIN!r} AND lat <= {_LAT_MAX!r}", name="ck_spots_lat_range"),
        CheckConstraint(f"lon >= {_LON_MIN!r} AND lon <= {_LON_MAX!r}", name="ck_spots_lon_range"),
        CheckConstraint(
            "sea_bearing_deg >= 0 AND sea_bearing_deg <= 359", name="ck_spots_sea_bearing_deg"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)  # 度
    lon: Mapped[float] = mapped_column(Float, nullable=False)  # 度
    spot_type: Mapped[SpotType] = mapped_column(
        Enum(
            SpotType,
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=_spot_type_values,
            validate_strings=True,
            name="ck_spots_spot_type",
        ),
        nullable=False,
    )
    sea_bearing_deg: Mapped[int] = mapped_column(Integer, nullable=False)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_comparison_target: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    tide_station_override: Mapped[str | None] = mapped_column(String(2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)

    def __repr__(self) -> str:
        return f"SpotRecord(id={self.id!r}, name={self.name!r})"
