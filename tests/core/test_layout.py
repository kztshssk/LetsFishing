"""共通レイアウトの登録データと機能モジュールの型のテスト（8.2, 8.10）。"""

import asyncio
import dataclasses
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI

from app.core.features import FeatureModule, StaticMount
from app.core.layout import (
    REQUIRED_ATTRIBUTIONS,
    AttributionEntry,
    LayoutContext,
    NavItem,
    build_layout_context,
)

# --- REQUIRED_ATTRIBUTIONS -----------------------------------------------------------------


def test_required_attributions_keys_in_fixed_order() -> None:
    assert [a.key for a in REQUIRED_ATTRIBUTIONS] == ["osm", "open_meteo", "jma"]


def test_required_attributions_texts_urls_and_licenses() -> None:
    by_key = {a.key: a for a in REQUIRED_ATTRIBUTIONS}

    assert by_key["osm"] == AttributionEntry(
        key="osm",
        text="© OpenStreetMap contributors",
        url="https://www.openstreetmap.org/copyright",
        license_note=None,
    )
    assert by_key["open_meteo"] == AttributionEntry(
        key="open_meteo",
        text="Weather data by Open-Meteo.com",
        url="https://open-meteo.com/",
        license_note="CC BY 4.0",
    )
    assert by_key["jma"] == AttributionEntry(
        key="jma",
        text="出典：気象庁ホームページ（潮位表）を加工して作成",
        url="https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php",
        license_note="政府標準利用規約 2.0",
    )


def test_required_attributions_is_immutable() -> None:
    assert isinstance(REQUIRED_ATTRIBUTIONS, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        REQUIRED_ATTRIBUTIONS[0].text = "changed"  # type: ignore[misc]


# --- build_layout_context ------------------------------------------------------------------


def test_build_layout_context_without_extras_has_only_required() -> None:
    ctx = build_layout_context("LetsFishing", [], [])

    assert isinstance(ctx, LayoutContext)
    assert ctx.app_name == "LetsFishing"
    assert ctx.nav_items == ()
    assert ctx.attributions == REQUIRED_ATTRIBUTIONS


def test_build_layout_context_ignores_extra_with_required_key() -> None:
    override = AttributionEntry(key="open_meteo", text="上書き", url=None, license_note=None)

    ctx = build_layout_context("LetsFishing", [], [override])

    assert ctx.attributions == REQUIRED_ATTRIBUTIONS
    assert override not in ctx.attributions


def test_build_layout_context_appends_extra_with_new_key_after_required() -> None:
    extra = AttributionEntry(
        key="extra", text="追加の出典", url="https://example.com/", license_note=None
    )
    dup_extra = AttributionEntry(key="extra", text="2件目", url=None, license_note=None)
    other = AttributionEntry(key="other", text="別の出典", url=None, license_note="MIT")

    ctx = build_layout_context("LetsFishing", [], [extra, dup_extra, other])

    assert [a.key for a in ctx.attributions] == ["osm", "open_meteo", "jma", "extra", "other"]
    assert ctx.attributions[:3] == REQUIRED_ATTRIBUTIONS
    assert ctx.attributions[3] is extra
    assert ctx.attributions[4] is other


def test_build_layout_context_sorts_nav_items_by_order_then_label() -> None:
    items = [
        NavItem(label="比較", href="/compare", order=30),
        NavItem(label="釣り場", href="/spots", order=10),
        NavItem(label="B", href="/b"),
        NavItem(label="A", href="/a"),
        NavItem(label="海況", href="/conditions", order=20),
    ]

    ctx = build_layout_context("LetsFishing", items, [])

    assert [n.href for n in ctx.nav_items] == ["/spots", "/conditions", "/compare", "/a", "/b"]
    assert isinstance(ctx.nav_items, tuple)


def test_nav_item_default_order() -> None:
    assert NavItem(label="x", href="/x").order == 100


def test_build_layout_context_accepts_iterables() -> None:
    ctx = build_layout_context(
        "LetsFishing",
        (n for n in [NavItem("釣り場", "/spots", 10)]),
        (a for a in [AttributionEntry("extra", "追加", None, None)]),
    )

    assert ctx.nav_items == (NavItem("釣り場", "/spots", 10),)
    assert [a.key for a in ctx.attributions] == ["osm", "open_meteo", "jma", "extra"]


# --- FeatureModule ---------------------------------------------------------------------------


def test_feature_module_defaults_are_empty() -> None:
    feature = FeatureModule(name="dummy")

    assert feature.routers == ()
    assert feature.static_mounts == ()
    assert feature.nav_items == ()
    assert feature.attributions == ()
    assert feature.startup_hooks == ()
    assert feature.shutdown_hooks == ()


def test_feature_module_holds_registration_data_and_is_frozen(tmp_path: Path) -> None:
    router = APIRouter()
    mount = StaticMount(url_path="/static/dummy", directory=tmp_path, name="dummy-static")
    nav = NavItem("ダミー", "/dummy", 50)
    extra = AttributionEntry("dummy", "ダミー出典", None, None)
    calls: list[str] = []

    def sync_hook(app: FastAPI) -> None:
        calls.append(f"sync:{app.title}")

    async def async_hook(app: FastAPI) -> None:
        calls.append(f"async:{app.title}")

    feature = FeatureModule(
        name="dummy",
        routers=(router,),
        static_mounts=(mount,),
        nav_items=(nav,),
        attributions=(extra,),
        startup_hooks=(sync_hook, async_hook),
        shutdown_hooks=(async_hook,),
    )

    assert feature.routers == (router,)
    assert feature.static_mounts[0].directory == tmp_path
    assert feature.static_mounts[0].name == "dummy-static"
    assert feature.nav_items == (nav,)
    assert feature.attributions == (extra,)
    with pytest.raises(dataclasses.FrozenInstanceError):
        feature.name = "other"  # type: ignore[misc]

    app = FastAPI(title="t")
    for hook in feature.startup_hooks:
        result = hook(app)
        if result is not None:
            asyncio.run(result)
    assert calls == ["sync:t", "async:t"]
