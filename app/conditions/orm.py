"""条件データのキャッシュテーブルの ORM マッピング（非公開）。

``app.conditions`` の外から import しない。読み書きは ``app.conditions.cache.ConditionsCache``
だけが行い、ORM エンティティは外に出さない（DTO の ``ForecastCacheEntry`` /
``TideTableCacheEntry`` に変換して返す）。

このモジュールを import すると 2 つのテーブルが共通 ``Base.metadata`` に登録される
（``app.conditions.feature`` が import して ``init_db`` の対象にする）。日時列は ``TZDateTime``
（UTC で保存し、Asia/Tokyo aware で読み出す）。主キーで 1 キー 1 行とし、上書きで更新する。
"""

from datetime import date, datetime

from sqlalchemy import Date, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TZDateTime


class ForecastCacheRecord(Base):
    """``conditions_forecast_cache``: Open-Meteo の気象予報・海洋予報の生応答。

    キーはソース（``forecast`` / ``marine``）と丸め座標の整数キー（丸め値 × 10^decimals）。
    """

    __tablename__ = "conditions_forecast_cache"

    source: Mapped[str] = mapped_column(String, primary_key=True)
    lat_key_e: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    lon_key_e: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    window_start: Mapped[date] = mapped_column(Date, nullable=False)
    window_end: Mapped[date] = mapped_column(Date, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)


class TideTableCacheRecord(Base):
    """``conditions_tide_table_cache``: 気象庁潮位表（地点・年ごと）の本文または 404 記録。"""

    __tablename__ = "conditions_tide_table_cache"

    station_code: Mapped[str] = mapped_column(String, primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
