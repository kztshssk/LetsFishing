"""距離・日本周辺範囲判定・座標丸め（GeoCalc）。I/O を持たない純粋関数。

日本周辺の範囲は ``app.core.geo`` の定数を参照し、本機能に数値を重複定義しない。
"""

import math
from decimal import ROUND_HALF_UP, Decimal

from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """2 点間の大円距離（km）をハバーサイン公式で返す（地球半径 6371.0 km）。"""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def is_within_japan_area(lat: float, lon: float) -> bool:
    """緯度・経度が日本周辺の対象範囲（両端を含む）にあるかを返す。"""
    lat_min, lat_max = JAPAN_LAT_RANGE
    lon_min, lon_max = JAPAN_LON_RANGE
    return lat_min <= lat <= lat_max and lon_min <= lon <= lon_max


def round_coord(value: float, decimals: int) -> float:
    """座標を小数 ``decimals`` 桁に丸める（キャッシュキー用）。

    浮動小数の表現誤差や銀行丸めで結果が揺れないよう、10 進表記に対して
    四捨五入（半分は 0 から遠い方）を行う。
    """
    if decimals < 0:
        raise ValueError(f"decimals must be >= 0: {decimals}")
    quantum = Decimal(1).scaleb(-decimals)
    return float(Decimal(repr(value)).quantize(quantum, rounding=ROUND_HALF_UP))
