"""共通テンプレート環境と共通レイアウト画面のテスト（8.1, 8.2, 8.9）。

テンプレートは ``app.core.templating.templates`` の Jinja2 環境で直接描画し、
``build_layout_context`` で作った ``LayoutContext`` を ``layout`` として渡す。
"""

from pathlib import Path

import pytest
from fastapi.templating import Jinja2Templates

from app.core.layout import AttributionEntry, LayoutContext, NavItem, build_layout_context
from app.core.templating import (
    CORE_TEMPLATES_DIR,
    build_templates,
    discover_template_dirs,
    templates,
)

APP_DIR = Path(__file__).resolve().parents[2] / "app"
HTMX_SRC = "https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js"
HTMX_SRI = "sha384-HGfztofotfshcF7+8n44JQL2oJmowVChPTg48S+jvZoztPfvwD79OC/LTtG6dMp+"


@pytest.fixture
def layout() -> LayoutContext:
    return build_layout_context(
        "LetsFishing",
        [NavItem("海況", "/conditions", 20), NavItem("釣り場", "/spots", 10)],
        [AttributionEntry("extra", "追加の出典テキスト", None, None)],
    )


def render(name: str, **context: object) -> str:
    return templates.get_template(name).render(**context)


# --- テンプレート環境 ----------------------------------------------------------------------


def test_templates_is_single_shared_jinja2templates() -> None:
    assert isinstance(templates, Jinja2Templates)


def test_core_templates_dir_is_absolute_and_exists() -> None:
    assert CORE_TEMPLATES_DIR.is_absolute()
    assert CORE_TEMPLATES_DIR == APP_DIR / "core" / "templates"
    assert (CORE_TEMPLATES_DIR / "base.html").is_file()


def test_discover_template_dirs_core_first_then_existing_feature_dirs(tmp_path: Path) -> None:
    core = tmp_path / "core" / "templates"
    core.mkdir(parents=True)
    (tmp_path / "spots" / "templates").mkdir(parents=True)
    (tmp_path / "conditions" / "templates").mkdir(parents=True)
    (tmp_path / "comparison").mkdir()  # templates なしは含めない

    dirs = discover_template_dirs(tmp_path)

    assert dirs == [core, tmp_path / "conditions" / "templates", tmp_path / "spots" / "templates"]
    assert all(d.is_absolute() for d in dirs)


def test_build_templates_resolves_core_base_from_feature_template(tmp_path: Path) -> None:
    core = tmp_path / "core" / "templates"
    core.mkdir(parents=True)
    (core / "base.html").write_text(
        "<body>{{ layout.app_name }}{% block content %}{% endblock %}</body>", encoding="utf-8"
    )
    feature_dir = tmp_path / "demo" / "templates" / "demo"
    feature_dir.mkdir(parents=True)
    (feature_dir / "page.html").write_text(
        '{% extends "base.html" %}{% block content %}<p>デモ画面</p>{% endblock %}',
        encoding="utf-8",
    )

    built = build_templates(tmp_path)
    html = built.get_template("demo/page.html").render(
        layout=build_layout_context("LetsFishing", [], [])
    )

    assert isinstance(built, Jinja2Templates)
    assert html == "<body>LetsFishing<p>デモ画面</p></body>"


def test_autoescape_is_enabled_for_html(layout: LayoutContext) -> None:
    html = templates.env.from_string(
        '{% extends "base.html" %}{% block content %}{{ memo }}{% endblock %}'
    ).render(layout=layout, memo="<script>alert(1)</script>")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


# --- base.html ---------------------------------------------------------------------------------


def test_base_renders_header_with_app_name_and_nav_in_order(layout: LayoutContext) -> None:
    html = render("base.html", layout=layout)

    assert '<html lang="ja">' in html
    assert "<header" in html and "<main" in html and "<footer" in html
    assert "<nav" in html
    assert "LetsFishing" in html
    assert '<a href="/spots">釣り場</a>' in html
    assert '<a href="/conditions">海況</a>' in html
    assert html.index('href="/spots"') < html.index('href="/conditions"')


def test_base_loads_htmx_204_with_sri_and_common_css(layout: LayoutContext) -> None:
    html = render("base.html", layout=layout)

    assert f'src="{HTMX_SRC}"' in html
    assert f'integrity="{HTMX_SRI}"' in html
    assert 'crossorigin="anonymous"' in html
    assert 'href="/static/core/app.css"' in html


def test_base_footer_shows_three_required_attributions_and_extras(layout: LayoutContext) -> None:
    html = render("base.html", layout=layout)
    footer = html[html.index("<footer") :]

    assert '<a href="https://www.openstreetmap.org/copyright"' in footer
    assert "© OpenStreetMap contributors" in footer
    assert '<a href="https://open-meteo.com/"' in footer
    assert "Weather data by Open-Meteo.com" in footer
    assert "CC BY 4.0" in footer
    assert "出典：気象庁ホームページ（潮位表）を加工して作成" in footer
    assert "政府標準利用規約 2.0" in footer
    assert "追加の出典テキスト" in footer
    positions = [
        footer.index("OpenStreetMap"),
        footer.index("Open-Meteo"),
        footer.index("気象庁"),
        footer.index("追加の出典テキスト"),
    ]
    assert positions == sorted(positions)


def test_base_blocks_can_be_overridden_by_child(layout: LayoutContext) -> None:
    html = templates.env.from_string(
        '{% extends "base.html" %}'
        "{% block title %}一覧 | {{ layout.app_name }}{% endblock %}"
        '{% block head_extra %}<link rel="stylesheet" href="/leaflet.css">{% endblock %}'
        "{% block content %}<h1>本文</h1>{% endblock %}"
    ).render(layout=layout)

    assert "<title>一覧 | LetsFishing</title>" in html
    head = html[: html.index("</head>")]
    assert '<link rel="stylesheet" href="/leaflet.css">' in head
    main = html[html.index("<main") : html.index("</main>")]
    assert "<h1>本文</h1>" in main
    assert "© OpenStreetMap contributors" in html  # 継承しても出典は表示される


def test_base_reads_layout_from_request_app_state(layout: LayoutContext) -> None:
    class _State:
        pass

    class _App:
        state = _State()

    class _URL:
        path = "/spots"

    class _Request:
        app = _App()
        url = _URL()

    _Request.app.state.layout = layout

    html = render("base.html", request=_Request())

    assert "LetsFishing" in html
    assert '<a href="/spots" aria-current="page">釣り場</a>' in html
    assert "Weather data by Open-Meteo.com" in html


# --- errors/not_found.html ---------------------------------------------------------------------


def test_not_found_shows_default_message_and_link_to_top(layout: LayoutContext) -> None:
    html = render("errors/not_found.html", layout=layout)

    main = html[html.index("<main") : html.index("</main>")]
    assert "ページが見つかりません" in main
    assert 'href="/"' in main
    assert "LetsFishing" in html
    assert "CC BY 4.0" in html


def test_not_found_message_can_be_replaced(layout: LayoutContext) -> None:
    html = render("errors/not_found.html", layout=layout, message="釣り場が見つかりません")

    assert "釣り場が見つかりません" in html
    assert "ページが見つかりません" not in html


def test_common_css_exists() -> None:
    css = APP_DIR / "core" / "static" / "app.css"
    assert css.is_file()
    assert css.read_text(encoding="utf-8").strip()
