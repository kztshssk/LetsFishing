"""表示ラベル（Labels）: コード値・数値を日本語の表示文字列に変換する。

対応する要件: 3.1, 3.2, 3.3, 3.4, 4.3, 8.3。

- 天気コード（Open-Meteo が返す WMO コード 28 値）の表示名。
  表にないコードは「天気コード n」（3.3, 3.4）
- 風向の 16 方位（3.1）
- 風向関係・潮の動き・ソースの種類・潮位のソース・潮位の代替理由の表示名（3.1, 3.2, 4.3, 8.3）
- 潮回りの表示名は上流の ``TIDE_PHASE_LABELS_JA`` をそのまま使う（重複定義しない）

風向関係の表示名は、採点の根拠文と同じ定義（``scoring`` の ``_WIND_RELATION_NAMES_JA``）を
読み取り専用で公開する。依存の向きは ``scoring`` → ``labels`` で、``scoring`` は ``labels`` を
インポートしない。

I/O を持たない純粋モジュール。
"""

import math
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from app.comparison.scoring import _WIND_RELATION_NAMES_JA, WindRelation
from app.comparison.tide_view import TideMovement
from app.conditions.models import (
    TIDE_PHASE_LABELS_JA,
    SourceKind,
    TideFallbackReason,
    TideSource,
)

__all__ = [
    "SOURCE_KIND_LABELS_JA",
    "TIDE_FALLBACK_REASON_LABELS_JA",
    "TIDE_MOVEMENT_LABELS_JA",
    "TIDE_PHASE_LABELS_JA",
    "TIDE_SOURCE_LABELS_JA",
    "WEATHER_CODE_LABELS_JA",
    "WIND_RELATION_LABELS_JA",
    "compass16_ja",
    "weather_label",
]

WEATHER_CODE_LABELS_JA: Final[Mapping[int, str]] = MappingProxyType(
    {
        0: "快晴",
        1: "晴れ",
        2: "晴れ時々曇り",
        3: "曇り",
        45: "霧",
        48: "着氷性の霧",
        51: "弱い霧雨",
        53: "霧雨",
        55: "強い霧雨",
        56: "弱い着氷性の霧雨",
        57: "強い着氷性の霧雨",
        61: "弱い雨",
        63: "雨",
        65: "強い雨",
        66: "弱い着氷性の雨",
        67: "強い着氷性の雨",
        71: "弱い雪",
        73: "雪",
        75: "強い雪",
        77: "霧雪",
        80: "弱いにわか雨",
        81: "にわか雨",
        82: "激しいにわか雨",
        85: "弱いにわか雪",
        86: "強いにわか雪",
        95: "雷雨",
        96: "雷雨（弱いひょう）",
        99: "雷雨（強いひょう）",
    }
)


def weather_label(code: int | None) -> str | None:
    """天気コードの表示名。表にないコードは「天気コード n」、欠損（None）は None（3.3, 3.4）。"""
    if code is None:
        return None
    return WEATHER_CODE_LABELS_JA.get(code, f"天気コード {code}")


_COMPASS16_JA: Final[tuple[str, ...]] = (
    "北",
    "北北東",
    "北東",
    "東北東",
    "東",
    "東南東",
    "南東",
    "南南東",
    "南",
    "南南西",
    "南西",
    "西南西",
    "西",
    "西北西",
    "北西",
    "北北西",
)


def compass16_ja(deg: float | None) -> str | None:
    """方位角（度）を 16 方位の日本語にする。欠損（None）は None（3.1）。

    各方位は中心 ±11.25° の範囲（下限を含み上限を含まない）。11.25° は北北東、348.75° と 360° は北。
    """
    if deg is None:
        return None
    index = math.floor((deg % 360 + 11.25) / 22.5) % 16
    return _COMPASS16_JA[index]


WIND_RELATION_LABELS_JA: Final[Mapping[WindRelation, str]] = MappingProxyType(
    _WIND_RELATION_NAMES_JA
)

TIDE_MOVEMENT_LABELS_JA: Final[Mapping[TideMovement, str]] = MappingProxyType(
    {
        TideMovement.RISING: "上げ",
        TideMovement.FALLING: "下げ",
        TideMovement.NEAR_HIGH: "満潮付近",
        TideMovement.NEAR_LOW: "干潮付近",
    }
)

SOURCE_KIND_LABELS_JA: Final[Mapping[SourceKind, str]] = MappingProxyType(
    {
        SourceKind.FORECAST: "気象（風・降水・天気）",
        SourceKind.MARINE: "波",
        SourceKind.TIDE: "潮汐",
    }
)

TIDE_SOURCE_LABELS_JA: Final[Mapping[TideSource, str]] = MappingProxyType(
    {
        TideSource.JMA: "気象庁潮位表",
        TideSource.OPEN_METEO: "代替値（Open-Meteo 海面高度）",
    }
)

TIDE_FALLBACK_REASON_LABELS_JA: Final[Mapping[TideFallbackReason, str]] = MappingProxyType(
    {
        TideFallbackReason.NO_STATION_IN_RANGE: "近くに潮位表の観測地点がありません",
        TideFallbackReason.STATION_NOT_PUBLISHED: "観測地点の潮位表が公開されていません",
        TideFallbackReason.FETCH_FAILED: "潮位表を取得できませんでした",
        TideFallbackReason.INVALID_FORMAT: "潮位表の形式を読み取れませんでした",
        TideFallbackReason.DATES_NOT_COVERED: "潮位表に対象日が含まれていません",
    }
)
