"""日の出・日の入り（SunCalculator）。astral のラッパーで、I/O を持たない純粋関数。

外部ソースに依存せず算出する（要件 6.5）。算出できない値（極地の白夜・極夜など、
astral が ``ValueError`` を送出する場合）は ``None`` にする（要件 6.4）。
"""

from collections.abc import Callable
from datetime import date, datetime

from astral import Observer
from astral.sun import sunrise, sunset

from app.core.time import JST


def _safe(func: Callable[..., datetime], observer: Observer, day: date) -> datetime | None:
    try:
        return func(observer, date=day, tzinfo=JST)
    except ValueError:
        return None


def sun_times(lat: float, lon: float, day: date) -> tuple[datetime | None, datetime | None]:
    """指定座標・日付（Asia/Tokyo の暦日）の日の出・日の入りを JST の aware 時刻で返す。"""
    observer = Observer(latitude=lat, longitude=lon)
    return _safe(sunrise, observer, day), _safe(sunset, observer, day)
