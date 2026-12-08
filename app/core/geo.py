"""全機能が共有する地理定数（日本周辺の範囲と潮位観測地点コードの形式）。

spots の入力検証と ``spots`` テーブルの CHECK 制約、marine-conditions が同じ定数を参照する。
"""

JAPAN_LAT_RANGE: tuple[float, float] = (20.0, 46.0)  # 緯度（度）、両端を含む
JAPAN_LON_RANGE: tuple[float, float] = (122.0, 154.0)  # 経度（度）、両端を含む
# 気象庁潮位表の地点記号の形式（英大文字・数字2文字）
TIDE_STATION_CODE_PATTERN: str = r"^[A-Z0-9]{2}$"
