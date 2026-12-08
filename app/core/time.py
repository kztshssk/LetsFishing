"""日本時間（Asia/Tokyo）のユーティリティ。

``now_jst()`` は全機能が使う唯一の時計。機能コードで ``datetime.now()`` を直接呼ばない
（テストではこの関数をモンキーパッチして時刻を固定する）。
"""

from datetime import datetime
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def now_jst() -> datetime:
    """現在時刻を Asia/Tokyo の aware な datetime で返す。"""
    return datetime.now(JST)


def ensure_aware(dt: datetime) -> datetime:
    """aware な datetime をそのまま返す。naive な datetime は ``ValueError`` で拒否する。"""
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise ValueError(f"naive datetime is not allowed: {dt!r}")
    return dt
