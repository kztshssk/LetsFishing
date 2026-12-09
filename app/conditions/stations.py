"""観測地点マスタの読み込みと地点解決（TideStationRegistry）。

- マスタは UTF-8 の CSV（ヘッダー ``code,name,lat,lon``、緯度経度は 10 進度）。重複コード・欠損列・
  数値でない座標は ``StationMasterError``（起動時に検出する）
- 上書きコードがあれば、マスタにあればその属性と距離を、なければ ``name/lat/lon/distance_km=None``
  を ``selection=OVERRIDE`` で返す。上書き時は上限距離を適用しない（要件 4.1）
- 上書きがなければ最寄り地点を ``selection=NEAREST`` で返す（要件 4.2）。最寄りでも
  ``max_distance_km`` を超える場合は地点なし（``NO_STATION_IN_RANGE``）とする（要件 4.3）
- 運用者は CSV を差し替えて再起動する（または ``station_master_path`` で別ファイルを指定する）
  ことで、プログラムを変更せずにマスタを更新できる（要件 4.7）

同梱の ``data/tide_stations.csv`` は、気象庁「潮位表掲載地点一覧表（2026年）」
（https://www.data.jma.go.jp/kaiyou/db/tide/suisan/station.php ）の全 239 地点の地点記号・
掲載地点名・緯度経度（度分）を 10 進度（小数第 4 位）に変換して作成した。
"""

import csv
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.conditions.domain.geo import haversine_km
from app.conditions.models import StationSelection, TideFallbackReason, TideStationRef

CSV_COLUMNS: tuple[str, ...] = ("code", "name", "lat", "lon")


class StationMasterError(ValueError):
    """観測地点マスタの読み込みエラー（ファイルなし、ヘッダー不正、欠損列、重複コードなど）。"""


@dataclass(frozen=True)
class TideStation:
    code: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class StationResolution:
    station: TideStationRef | None
    no_station_reason: TideFallbackReason | None  # NO_STATION_IN_RANGE


class TideStationRegistry:
    """観測地点マスタを保持し、上書きまたは最寄りで地点を決める。"""

    def __init__(self, stations: Sequence[TideStation], max_distance_km: float) -> None:
        if not max_distance_km > 0:
            raise ValueError(f"max_distance_km must be > 0: {max_distance_km}")
        by_code: dict[str, TideStation] = {}
        for station in stations:
            if station.code in by_code:
                raise StationMasterError(f"duplicate station code: {station.code}")
            by_code[station.code] = station
        self._stations = tuple(stations)
        self._by_code = by_code
        self._max_distance_km = max_distance_km

    @property
    def stations(self) -> tuple[TideStation, ...]:
        """マスタの全地点（CSV の行順）。"""
        return self._stations

    @classmethod
    def from_csv(cls, path: Path, max_distance_km: float) -> "TideStationRegistry":
        """CSV を読み込んでレジストリを作る。形式不正は ``StationMasterError``。"""
        try:
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            raise StationMasterError(f"cannot read station master {path}: {exc}") from exc

        if not rows or tuple(cell.strip() for cell in rows[0]) != CSV_COLUMNS:
            raise StationMasterError(
                f"station master {path} must start with header {','.join(CSV_COLUMNS)}"
            )
        stations: list[TideStation] = []
        for line_no, row in enumerate(rows[1:], start=2):
            if not row:  # 空行は無視する
                continue
            stations.append(_parse_row(row, path, line_no))
        return cls(stations, max_distance_km)

    def resolve(self, lat: float, lon: float, override_code: str | None) -> StationResolution:
        """要求座標と上書きコードから地点を決める。"""
        if override_code is not None:
            return StationResolution(
                station=self._override_ref(lat, lon, override_code),
                no_station_reason=None,
            )

        nearest: TideStation | None = None
        nearest_km = math.inf
        for station in self._stations:
            distance = haversine_km(lat, lon, station.lat, station.lon)
            if distance < nearest_km:
                nearest, nearest_km = station, distance
        if nearest is None or nearest_km > self._max_distance_km:
            return StationResolution(
                station=None,
                no_station_reason=TideFallbackReason.NO_STATION_IN_RANGE,
            )
        return StationResolution(
            station=_to_ref(nearest, nearest_km, StationSelection.NEAREST),
            no_station_reason=None,
        )

    def _override_ref(self, lat: float, lon: float, code: str) -> TideStationRef:
        station = self._by_code.get(code)
        if station is None:
            # マスタが古くてもコードを優先して試す（属性は値なし）
            return TideStationRef(
                code=code,
                name=None,
                lat=None,
                lon=None,
                distance_km=None,
                selection=StationSelection.OVERRIDE,
            )
        distance = haversine_km(lat, lon, station.lat, station.lon)
        return _to_ref(station, distance, StationSelection.OVERRIDE)


def _to_ref(
    station: TideStation, distance_km: float, selection: StationSelection
) -> TideStationRef:
    return TideStationRef(
        code=station.code,
        name=station.name,
        lat=station.lat,
        lon=station.lon,
        distance_km=distance_km,
        selection=selection,
    )


def _parse_row(row: list[str], path: Path, line_no: int) -> TideStation:
    if len(row) != len(CSV_COLUMNS):
        raise StationMasterError(
            f"{path}:{line_no}: expected {len(CSV_COLUMNS)} columns, got {len(row)}"
        )
    code, name, lat_text, lon_text = (cell.strip() for cell in row)
    if not code or not name or not lat_text or not lon_text:
        raise StationMasterError(f"{path}:{line_no}: empty column in {row!r}")
    try:
        lat = float(lat_text)
        lon = float(lon_text)
    except ValueError as exc:
        raise StationMasterError(f"{path}:{line_no}: invalid coordinate in {row!r}") from exc
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise StationMasterError(f"{path}:{line_no}: invalid coordinate in {row!r}")
    return TideStation(code=code, name=name, lat=lat, lon=lon)
