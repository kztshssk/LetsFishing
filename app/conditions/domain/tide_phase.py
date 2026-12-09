"""月齢と潮回り（TidePhaseCalculator）。I/O を持たない純粋関数。

外部ソースに依存せず算出する（要件 6.5）。

- 朔は Meeus『Astronomical Algorithms』第 49 章の式（周期項と追加補正 A1〜A14）で求め、
  力学時（TT）から ΔT を引いて UT にする。
- 月齢は「その日の Asia/Tokyo 12:00 − 直前の朔」を日数で表したもの（要件 6.2）。
- 潮回りは次の対応表を月齢の整数部で引いて決める（要件 6.3）。
  旧暦日 ≒ 整数部＋1 の慣用表に対応する。

潮回り対応表（月齢の整数部 → 潮回り）::

    0, 1, 2         大潮
    3, 4, 5         中潮
    6, 7, 8         小潮
    9               長潮
    10              若潮
    11, 12          中潮
    13, 14, 15, 16  大潮
    17, 18, 19      中潮
    20, 21, 22      小潮
    23              長潮
    24              若潮
    25, 26, 27      中潮
    28, 29          大潮

整数部が 29 を超えることは通常ない（朔望月 ≈ 29.53 日）が、防御的に 29 に丸める。
"""

import math
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from types import MappingProxyType
from typing import Final

from app.conditions.models import TidePhase
from app.core.time import JST

_S, _M, _N, _L, _Y = (
    TidePhase.SPRING,
    TidePhase.MIDDLE,
    TidePhase.NEAP,
    TidePhase.LONG,
    TidePhase.YOUNG,
)

#: 潮回り対応表（モジュール docstring の表と同一。月齢の整数部 0〜29）
TIDE_PHASE_BY_MOON_AGE: Final[Mapping[int, TidePhase]] = MappingProxyType(
    {
        0: _S,
        1: _S,
        2: _S,
        3: _M,
        4: _M,
        5: _M,
        6: _N,
        7: _N,
        8: _N,
        9: _L,
        10: _Y,
        11: _M,
        12: _M,
        13: _S,
        14: _S,
        15: _S,
        16: _S,
        17: _M,
        18: _M,
        19: _M,
        20: _N,
        21: _N,
        22: _N,
        23: _L,
        24: _Y,
        25: _M,
        26: _M,
        27: _M,
        28: _S,
        29: _S,
    }
)

_MAX_INTEGER_PART: Final = 29
_SYNODIC_MONTH_DAYS: Final = 29.530588861
_UNIX_EPOCH_JD: Final = 2440587.5
_SECONDS_PER_DAY: Final = 86400.0

# Meeus 表 49.A の追加補正 A1〜A14: (定数項, k の係数, 振幅)
_ADDITIONAL_TERMS: Final = (
    (251.88, 0.016321, 0.000165),
    (251.83, 26.651886, 0.000164),
    (349.42, 36.412478, 0.000126),
    (84.66, 18.206239, 0.000110),
    (141.74, 53.303771, 0.000062),
    (207.14, 2.453732, 0.000060),
    (154.84, 7.306860, 0.000056),
    (34.52, 27.261239, 0.000047),
    (207.19, 0.121824, 0.000042),
    (291.34, 1.844379, 0.000040),
    (161.72, 24.198154, 0.000037),
    (239.56, 25.513099, 0.000035),
    (331.55, 3.592518, 0.000023),
)


def _sin_deg(x: float) -> float:
    return math.sin(math.radians(x))


def _new_moon_jde(k: int) -> float:
    """整数 k（2000 年 1 月 6 日の朔を 0 とする朔の番号）の朔の JDE（TT）を返す。"""
    t = k / 1236.85
    t2, t3, t4 = t * t, t**3, t**4
    jde = (
        2451550.09766
        + _SYNODIC_MONTH_DAYS * k
        + 0.00015437 * t2
        - 0.000000150 * t3
        + 0.00000000073 * t4
    )
    e = 1 - 0.002516 * t - 0.0000074 * t2
    m = 2.5534 + 29.10535670 * k - 0.0000014 * t2 - 0.00000011 * t3
    mp = 201.5643 + 385.81693528 * k + 0.0107582 * t2 + 0.00001238 * t3 - 0.000000058 * t4
    f = 160.7108 + 390.67050284 * k - 0.0016118 * t2 - 0.00000227 * t3 + 0.000000011 * t4
    omega = 124.7746 - 1.56375588 * k + 0.0020672 * t2 + 0.00000215 * t3

    jde += (
        -0.40720 * _sin_deg(mp)
        + 0.17241 * e * _sin_deg(m)
        + 0.01608 * _sin_deg(2 * mp)
        + 0.01039 * _sin_deg(2 * f)
        + 0.00739 * e * _sin_deg(mp - m)
        - 0.00514 * e * _sin_deg(mp + m)
        + 0.00208 * e * e * _sin_deg(2 * m)
        - 0.00111 * _sin_deg(mp - 2 * f)
        - 0.00057 * _sin_deg(mp + 2 * f)
        + 0.00056 * e * _sin_deg(2 * mp + m)
        - 0.00042 * _sin_deg(3 * mp)
        + 0.00042 * e * _sin_deg(m + 2 * f)
        + 0.00038 * e * _sin_deg(m - 2 * f)
        - 0.00024 * e * _sin_deg(2 * mp - m)
        - 0.00017 * _sin_deg(omega)
        - 0.00007 * _sin_deg(mp + 2 * m)
        + 0.00004 * _sin_deg(2 * mp - 2 * f)
        + 0.00004 * _sin_deg(3 * m)
        + 0.00003 * _sin_deg(mp + m - 2 * f)
        + 0.00003 * _sin_deg(2 * mp + 2 * f)
        - 0.00003 * _sin_deg(mp + m + 2 * f)
        + 0.00003 * _sin_deg(mp - m + 2 * f)
        - 0.00002 * _sin_deg(mp - m - 2 * f)
        - 0.00002 * _sin_deg(3 * mp + m)
        + 0.00002 * _sin_deg(4 * mp)
    )

    jde += 0.000325 * _sin_deg(299.77 + 0.107408 * k - 0.009173 * t2)
    for base, rate, amplitude in _ADDITIONAL_TERMS:
        jde += amplitude * _sin_deg(base + rate * k)
    return jde


def _delta_t_seconds(year: float) -> float:
    """ΔT（TT − UT、秒）の近似。Espenak & Meeus の 2005〜2050 年の多項式を使う。

    範囲外の年もこの式で外挿する（誤差は数十秒程度で、朔の誤差 10 分以内の要求には十分）。
    """
    t = year - 2000
    return 62.92 + 0.32217 * t + 0.005589 * t**2


def _jd_to_utc(jd: float) -> datetime:
    return datetime.fromtimestamp((jd - _UNIX_EPOCH_JD) * _SECONDS_PER_DAY, tz=UTC)


def _new_moon_utc(k: int) -> datetime:
    jde = _new_moon_jde(k)
    year = 2000 + (jde - 2451545.0) / 365.25
    return _jd_to_utc(jde - _delta_t_seconds(year) / _SECONDS_PER_DAY)


def previous_new_moon(at_utc: datetime) -> datetime:
    """``at_utc`` 以前（同時刻を含む）の直近の朔を UTC の aware 時刻で返す。

    naive な時刻は ``ValueError`` で拒否する。他のタイムゾーンは UTC に変換して扱う。
    """
    if at_utc.tzinfo is None or at_utc.tzinfo.utcoffset(at_utc) is None:
        raise ValueError(f"naive datetime is not allowed: {at_utc!r}")
    at = at_utc.astimezone(UTC)
    jd = at.timestamp() / _SECONDS_PER_DAY + _UNIX_EPOCH_JD
    k = math.floor((jd - 2451550.09766) / _SYNODIC_MONTH_DAYS)
    while _new_moon_utc(k) > at:
        k -= 1
    while _new_moon_utc(k + 1) <= at:
        k += 1
    return _new_moon_utc(k)


def moon_age_at_jst_noon(day: date) -> float:
    """``day``（Asia/Tokyo の暦日）の 12:00 JST 時点の月齢（直前の朔からの経過日数）を返す。"""
    noon = datetime(day.year, day.month, day.day, 12, 0, tzinfo=JST)
    return (noon - previous_new_moon(noon)) / timedelta(days=1)


def tide_phase_for_moon_age(moon_age_days: float) -> TidePhase:
    """月齢（日数）の整数部で潮回り対応表を引く。29 を超える整数部は 29 に丸める。

    負の月齢は ``ValueError`` で拒否する。
    """
    if moon_age_days < 0:
        raise ValueError(f"moon age must be >= 0: {moon_age_days}")
    integer_part = min(math.floor(moon_age_days), _MAX_INTEGER_PART)
    return TIDE_PHASE_BY_MOON_AGE[integer_part]
