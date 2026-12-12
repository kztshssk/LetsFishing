"""比較画面の HTTP エンドポイント（ComparisonRouter）。すべて GET の読み取り専用。

- ``GET /compare``: 比較画面の枠。参考値の注記・切り替え UI・一覧領域（読み込み中表示）・
  詳細パネルを描く。釣り場も条件データも読まず、一覧は ``/compare/grid`` を htmx で
  遅延読み込みする（11.1）
- 切り替えのリンクは ``href="/compare?..."``（JS なしでも遷移できる）と、一覧領域だけを
  取得する ``hx-get="/compare/grid?..."`` ＋ ``hx-push-url="/compare?..."`` を併せ持つ（2.7, 2.8）
- 依存はすべて差し替えられる: ``get_clock``（既定 ``app.core.time.now_jst``）、
  ``get_comparison_config``、``get_conditions_service``（``app.dependency_overrides``）

「今日」は要求ごとに ``today_in_jst(clock())`` で求める。
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.comparison.query import (
    ComparisonQuery,
    DateOption,
    ParsedQuery,
    RangeKey,
    StepHours,
    date_options,
    parse_comparison_query,
    to_query_string,
    today_in_jst,
)
from app.core.templating import templates
from app.core.time import now_jst

router = APIRouter()

Clock = Callable[[], datetime]

PAGE_PATH: Final[str] = "/compare"
GRID_PATH: Final[str] = "/compare/grid"

# 不正なクエリを既定値に置き換えたときの通知（2.9）
INVALID_QUERY_MESSAGE: Final[str] = (
    "指定された日付（または表示設定）が無効だったため既定の表示にしています"
)

STEP_LABELS_JA: Final[Mapping[StepHours, str]] = {1: "1 時間ごと", 3: "3 時間ごと"}
RANGE_LABELS_JA: Final[Mapping[RangeKey, str]] = {"all": "終日", "day": "日中"}


def get_clock() -> Clock:
    """FastAPI 依存。現在時刻（Asia/Tokyo の aware datetime）を返す時計。テストで差し替える。"""
    return now_jst


ClockDep = Annotated[Clock, Depends(get_clock)]


# --- 切り替え UI ------------------------------------------------------------------


@dataclass(frozen=True)
class ControlLink:
    """切り替え UI の 1 リンク。選んだときの正規化済みクエリ文字列を持つ。"""

    label: str
    sub_label: str | None  # 日付タブの「今日」「明日」など
    query_string: str
    selected: bool

    @property
    def page_url(self) -> str:
        return f"{PAGE_PATH}?{self.query_string}"

    @property
    def grid_url(self) -> str:
        return f"{GRID_PATH}?{self.query_string}"


@dataclass(frozen=True)
class ControlsView:
    """日付タブ・表示間隔・表示範囲の切り替え UI（``controls.html`` に渡す）。"""

    dates: tuple[ControlLink, ...]
    steps: tuple[ControlLink, ...]
    ranges: tuple[ControlLink, ...]


def _link(
    label: str, sub_label: str | None, target: ComparisonQuery, current: ComparisonQuery
) -> ControlLink:
    return ControlLink(
        label=label,
        sub_label=sub_label,
        query_string=to_query_string(target),
        selected=target == current,
    )


def build_controls(query: ComparisonQuery, options: tuple[DateOption, ...]) -> ControlsView:
    """選択中の ``query`` から各切り替え先のリンクを作る。

    各リンクは他の選択内容を保ったまま 1 項目だけ変える。
    """
    return ControlsView(
        dates=tuple(
            _link(option.label, option.relative_label, replace(query, date=option.date), query)
            for option in options
        ),
        steps=tuple(
            _link(label, None, replace(query, step=step), query)
            for step, label in STEP_LABELS_JA.items()
        ),
        ranges=tuple(
            _link(label, None, replace(query, range=range_key), query)
            for range_key, label in RANGE_LABELS_JA.items()
        ),
    )


# --- 枠 ----------------------------------------------------------------------------


def _parse(request: Request, clock: Clock) -> tuple[ParsedQuery, tuple[DateOption, ...]]:
    today = today_in_jst(clock())
    return parse_comparison_query(request.query_params, today), date_options(today)


@router.get(PAGE_PATH, response_class=HTMLResponse)
def page(request: Request, clock: ClockDep) -> HTMLResponse:
    """比較画面の枠（1.5, 2.7, 2.8, 6.1, 11.1）。釣り場・条件データは読まない。"""
    parsed, options = _parse(request, clock)
    query_string = to_query_string(parsed.query)
    return templates.TemplateResponse(
        request,
        "comparison/page.html",
        {
            "controls": build_controls(parsed.query, options),
            "grid_url": f"{GRID_PATH}?{query_string}",
            "invalid_query_message": INVALID_QUERY_MESSAGE if parsed.invalid_fields else None,
        },
    )
