"""出典定数と get_attributions / attributions_for の単体テスト（要件 9.1, 9.2, 9.3, 9.4）。"""

import pytest

from app.conditions.attribution import (
    JMA_TIDE_ATTRIBUTION,
    OPEN_METEO_ATTRIBUTION,
    attributions_for,
    get_attributions,
)
from app.conditions.models import Attribution
from app.core.layout import REQUIRED_ATTRIBUTIONS

_CORE_BY_KEY = {entry.key: entry for entry in REQUIRED_ATTRIBUTIONS}


def test_get_attributions_returns_open_meteo_then_jma() -> None:
    result = get_attributions()

    assert all(isinstance(item, Attribution) for item in result)
    assert [item.provider for item in result] == ["open_meteo", "jma"]
    assert result == [OPEN_METEO_ATTRIBUTION, JMA_TIDE_ATTRIBUTION]


@pytest.mark.parametrize("key", ["open_meteo", "jma"])
def test_attribution_matches_core_entry(key: str) -> None:
    core = _CORE_BY_KEY[key]
    (item,) = [a for a in get_attributions() if a.provider == key]

    assert item.text == core.text
    assert item.url == core.url
    assert item.license == core.license_note


def test_open_meteo_attribution_values() -> None:
    assert OPEN_METEO_ATTRIBUTION.provider == "open_meteo"
    assert OPEN_METEO_ATTRIBUTION.text == "Weather data by Open-Meteo.com"
    assert OPEN_METEO_ATTRIBUTION.url == "https://open-meteo.com/"
    assert OPEN_METEO_ATTRIBUTION.license == "CC BY 4.0"


def test_jma_attribution_values() -> None:
    assert JMA_TIDE_ATTRIBUTION.provider == "jma"
    assert JMA_TIDE_ATTRIBUTION.text == "出典：気象庁ホームページ（潮位表）を加工して作成"
    assert JMA_TIDE_ATTRIBUTION.url == "https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php"
    assert JMA_TIDE_ATTRIBUTION.license == "政府標準利用規約 2.0"


def test_get_attributions_returns_new_list_each_call() -> None:
    first = get_attributions()
    first.clear()

    assert len(get_attributions()) == 2


@pytest.mark.parametrize(
    ("used", "expected"),
    [
        (set(), []),
        ({"open_meteo"}, ["open_meteo"]),
        ({"jma"}, ["jma"]),
        ({"jma", "open_meteo"}, ["open_meteo", "jma"]),
    ],
)
def test_attributions_for_returns_only_used_in_canonical_order(
    used: set[str], expected: list[str]
) -> None:
    result = attributions_for(used)  # type: ignore[arg-type]

    assert [item.provider for item in result] == expected


def test_attributions_for_items_equal_constants() -> None:
    assert attributions_for({"jma"}) == [JMA_TIDE_ATTRIBUTION]
    assert attributions_for({"open_meteo"}) == [OPEN_METEO_ATTRIBUTION]


def test_attributions_for_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError):
        attributions_for({"osm"})  # type: ignore[arg-type]
