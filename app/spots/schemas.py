"""釣り場フォーム入力の検証と正規化（非公開）。

純粋な層: I/O を持たず、``app.core`` と ``app.spots.models`` だけを import する。
座標範囲と潮位観測地点コードの形式は ``app.core.geo`` の定数を参照し、ここでは再定義しない。
"""

import math
import re
from collections.abc import Mapping
from typing import Annotated

from pydantic import BaseModel, Field

from app.core.geo import JAPAN_LAT_RANGE, JAPAN_LON_RANGE, TIDE_STATION_CODE_PATTERN
from app.spots.models import SpotType

NAME_MAX_LEN = 50
MEMO_MAX_LEN = 1000
BEARING_MIN_DEG = 0
BEARING_MAX_DEG = 359

FormErrors = dict[str, str]  # フィールド名 → 日本語メッセージ。位置欄は "location" キー

_TIDE_STATION_CODE_RE = re.compile(TIDE_STATION_CODE_PATTERN)
# 方位は ASCII の整数表記だけを受け付ける（"12.5"・"1_0"・全角数字・指数表記は不可）
_INT_RE = re.compile(r"-?[0-9]+", re.ASCII)


def _fmt_deg(value: float) -> str:
    return f"{value:g}"


MSG_NAME_REQUIRED = "名前を入力してください"
MSG_NAME_TOO_LONG = f"名前は{NAME_MAX_LEN}文字以内で入力してください"
MSG_LOCATION_MISSING = "地図をクリックして位置を指定してください"
MSG_LOCATION_OUT_OF_RANGE = (
    f"日本周辺（緯度{_fmt_deg(JAPAN_LAT_RANGE[0])}〜{_fmt_deg(JAPAN_LAT_RANGE[1])}度、"
    f"経度{_fmt_deg(JAPAN_LON_RANGE[0])}〜{_fmt_deg(JAPAN_LON_RANGE[1])}度）の範囲外です"
)
MSG_SPOT_TYPE_INVALID = (
    "種別を" + "".join(f"「{t.label_ja}」" for t in SpotType) + "から選んでください"
)
MSG_BEARING_INVALID = (
    f"海側の方位は{BEARING_MIN_DEG}〜{BEARING_MAX_DEG}の整数（度）で入力してください"
)
MSG_MEMO_TOO_LONG = f"メモは{MEMO_MAX_LEN}文字以内で入力してください"
MSG_TIDE_STATION_INVALID = "観測地点コードは英数字2文字で入力してください（例: TK）"


class SpotInput(BaseModel):
    """検証・正規化済みの釣り場入力。SpotService の登録・更新に渡す。"""

    name: Annotated[str, Field(min_length=1, max_length=NAME_MAX_LEN)]  # strip 後 1〜50 文字
    lat: Annotated[float, Field(ge=JAPAN_LAT_RANGE[0], le=JAPAN_LAT_RANGE[1])]
    lon: Annotated[float, Field(ge=JAPAN_LON_RANGE[0], le=JAPAN_LON_RANGE[1])]
    spot_type: SpotType
    # 岸から海へ向かう方向。北=0、時計回り（3.1）
    sea_bearing_deg: Annotated[int, Field(ge=BEARING_MIN_DEG, le=BEARING_MAX_DEG)]
    memo: Annotated[str | None, Field(max_length=MEMO_MAX_LEN)] = None  # 空なら None
    is_comparison_target: bool = True  # 新規登録時の初期値は「比較対象にする」（1.5）
    # 英大文字化済み、TIDE_STATION_CODE_PATTERN に一致。空なら None（上書き解除、5.3）
    tide_station_override: Annotated[str | None, Field(pattern=TIDE_STATION_CODE_PATTERN)] = None


def _text(form: Mapping[str, str], key: str) -> str:
    value = form.get(key)
    return value.strip() if isinstance(value, str) else ""


def _parse_coord(raw: str) -> float | None:
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _in_range(value: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] <= value <= bounds[1]


def parse_spot_form(form: Mapping[str, str]) -> SpotInput | FormErrors:
    """フォーム値を検証し、``SpotInput`` か全フィールド分のエラーを返す（2.9 のため集約する）。"""
    errors: FormErrors = {}

    # 名前（2.1）
    name = _text(form, "name")
    if not name:
        errors["name"] = MSG_NAME_REQUIRED
    elif len(name) > NAME_MAX_LEN:
        errors["name"] = MSG_NAME_TOO_LONG

    # 位置（2.3, 2.4）
    lat = _parse_coord(_text(form, "lat"))
    lon = _parse_coord(_text(form, "lon"))
    if lat is None or lon is None:
        errors["location"] = MSG_LOCATION_MISSING
    elif not (_in_range(lat, JAPAN_LAT_RANGE) and _in_range(lon, JAPAN_LON_RANGE)):
        errors["location"] = MSG_LOCATION_OUT_OF_RANGE

    # 種別（2.5）
    spot_type: SpotType | None = None
    try:
        spot_type = SpotType(_text(form, "spot_type"))
    except ValueError:
        errors["spot_type"] = MSG_SPOT_TYPE_INVALID

    # 海側の方位（2.6, 3.1）
    bearing: int | None = None
    raw_bearing = _text(form, "sea_bearing_deg")
    if _INT_RE.fullmatch(raw_bearing):
        bearing = int(raw_bearing)
        if not BEARING_MIN_DEG <= bearing <= BEARING_MAX_DEG:
            bearing = None
    if bearing is None:
        errors["sea_bearing_deg"] = MSG_BEARING_INVALID

    # メモ（1.6, 2.7）
    memo: str | None = _text(form, "memo") or None
    if memo is not None and len(memo) > MEMO_MAX_LEN:
        errors["memo"] = MSG_MEMO_TOO_LONG

    # 比較対象フラグ: チェックボックスは値の有無で真偽を決める（1.5）
    is_comparison_target = bool(form.get("is_comparison_target"))

    # 潮位観測地点コード（1.7, 2.8, 2.10）: 形式のみ検証し、実在は確認しない
    raw_code = _text(form, "tide_station_override")
    tide_station_override: str | None = None
    if raw_code:
        # ASCII 以外は upper() で "ß" → "SS" のように化けるため先に弾く
        code = raw_code.upper()
        if raw_code.isascii() and _TIDE_STATION_CODE_RE.fullmatch(code):
            tide_station_override = code
        else:
            errors["tide_station_override"] = MSG_TIDE_STATION_INVALID

    if errors:
        return errors

    assert lat is not None and lon is not None
    assert spot_type is not None and bearing is not None
    return SpotInput(
        name=name,
        lat=lat,
        lon=lon,
        spot_type=spot_type,
        sea_bearing_deg=bearing,
        memo=memo,
        is_comparison_target=is_comparison_target,
        tide_station_override=tide_station_override,
    )
