"""共通レイアウトに描画するナビ項目と出典の定義・マージ。

- ``REQUIRED_ATTRIBUTIONS`` は出典の文言・URL・ライセンス表記の唯一の正本
  （キー ``osm`` / ``open_meteo`` / ``jma`` で固定）。後続機能はここから自分の出典定数を組み立て、
  文言を重複定義しない
- ``build_layout_context`` は必須出典を先頭に固定し、機能が渡した出典のうち既出キーのものを無視する
- 生成した ``LayoutContext`` は ``app.state.layout`` に保持し、``base.html`` が描画する
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class NavItem:
    """共通ヘッダーのナビ項目。``order`` の昇順（同順位は ``label`` 順）に表示する。"""

    label: str  # 例: "釣り場"
    href: str  # 例: "/spots"
    order: int = 100


@dataclass(frozen=True)
class AttributionEntry:
    """共通フッターに表示する出典。``key`` は重複排除に使う。"""

    key: str  # "osm" | "open_meteo" | "jma" | 機能が追加するキー
    text: str  # 表示文言
    url: str | None  # リンク先（なければ None）
    license_note: str | None  # 例: "CC BY 4.0"


# 表示順 osm → open_meteo → jma。出典の文言・URL・ライセンス表記の唯一の正本
REQUIRED_ATTRIBUTIONS: tuple[AttributionEntry, ...] = (
    AttributionEntry(
        key="osm",
        text="© OpenStreetMap contributors",
        url="https://www.openstreetmap.org/copyright",
        license_note=None,
    ),
    AttributionEntry(
        key="open_meteo",
        text="Weather data by Open-Meteo.com",
        url="https://open-meteo.com/",
        license_note="CC BY 4.0",
    ),
    AttributionEntry(
        key="jma",
        text="出典：気象庁ホームページ（潮位表）を加工して作成",
        url="https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php",
        license_note="政府標準利用規約 2.0",
    ),
)


@dataclass(frozen=True)
class LayoutContext:
    """共通レイアウトの描画に使う値（アプリ名・ナビ項目・出典）。"""

    app_name: str
    nav_items: tuple[NavItem, ...]
    attributions: tuple[AttributionEntry, ...]


def build_layout_context(
    app_name: str,
    nav_items: Iterable[NavItem],
    extra_attributions: Iterable[AttributionEntry],
) -> LayoutContext:
    """レイアウト文脈を作る。

    出典は ``REQUIRED_ATTRIBUTIONS`` を先頭に置き、``extra_attributions`` のうち ``key`` が既出の
    ものは無視する（必須文言を機能側で上書きできない）。
    ナビ項目は ``order``、``label`` の順で並べる。
    """
    attributions = list(REQUIRED_ATTRIBUTIONS)
    seen_keys = {entry.key for entry in attributions}
    for entry in extra_attributions:
        if entry.key in seen_keys:
            continue
        seen_keys.add(entry.key)
        attributions.append(entry)

    sorted_nav = tuple(sorted(nav_items, key=lambda item: (item.order, item.label)))
    return LayoutContext(
        app_name=app_name,
        nav_items=sorted_nav,
        attributions=tuple(attributions),
    )
