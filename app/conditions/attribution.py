"""条件データの出典情報（Open-Meteo / 気象庁）。

出典の文言・リンク・ライセンス表記は ``app.core.layout.REQUIRED_ATTRIBUTIONS``
（キー ``open_meteo`` / ``jma``）を唯一の正本とし、本モジュールはそれを ``Attribution`` に写すだけで
文字列を書かない。出典フッターは core が ``REQUIRED_ATTRIBUTIONS`` から描画するため、本機能の
``FeatureModule.attributions`` は空のままにする。

本機能で ``app.core.layout`` をインポートしてよいのは本モジュールだけ。
"""

from typing import Final, Literal

from app.conditions.models import Attribution
from app.core.layout import REQUIRED_ATTRIBUTIONS

AttributionProvider = Literal["open_meteo", "jma"]


def _from_core(key: AttributionProvider) -> Attribution:
    """``REQUIRED_ATTRIBUTIONS`` の該当項目を ``Attribution`` に変換する。"""
    for entry in REQUIRED_ATTRIBUTIONS:
        if entry.key == key:
            if entry.url is None:
                raise ValueError(f"REQUIRED_ATTRIBUTIONS[{key!r}] has no url")
            return Attribution(
                provider=key,
                text=entry.text,
                url=entry.url,
                license=entry.license_note,
            )
    raise LookupError(f"REQUIRED_ATTRIBUTIONS has no entry for key {key!r}")


OPEN_METEO_ATTRIBUTION: Final[Attribution] = _from_core("open_meteo")
JMA_TIDE_ATTRIBUTION: Final[Attribution] = _from_core("jma")

# 表示順（open_meteo → jma）
_ALL_ATTRIBUTIONS: Final[tuple[Attribution, ...]] = (OPEN_METEO_ATTRIBUTION, JMA_TIDE_ATTRIBUTION)


def get_attributions() -> list[Attribution]:
    """本機能が使い得るすべての出典を返す（常に Open-Meteo、気象庁の順。要件 9.4）。"""
    return list(_ALL_ATTRIBUTIONS)


def attributions_for(used: set[AttributionProvider]) -> list[Attribution]:
    """使ったソースの出典だけを表示順で返す（要件 9.1）。

    未知の provider が含まれる場合は ``ValueError``。
    """
    unknown = set(used) - {item.provider for item in _ALL_ATTRIBUTIONS}
    if unknown:
        raise ValueError(f"unknown attribution provider(s): {sorted(unknown)!r}")
    return [item for item in _ALL_ATTRIBUTIONS if item.provider in used]
