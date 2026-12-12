"""比較画面の HTTP エンドポイント（ComparisonRouter）。すべて GET の読み取り専用。

- ``GET /compare``: 比較画面の枠。参考値の注記・切り替え UI・一覧領域（読み込み中表示）・
  詳細パネルを描く。釣り場も条件データも読まず、一覧は ``/compare/grid`` を htmx で
  遅延読み込みする（11.1）
- 切り替えのリンクは ``href="/compare?..."``（JS なしでも遷移できる）と、一覧領域だけを
  取得する ``hx-get="/compare/grid?..."`` ＋ ``hx-push-url="/compare?..."`` を併せ持つ（2.7, 2.8）
- ``GET /compare/grid``: 一覧の部分 HTML。比較対象の釣り場を名前順で読み（同期の読み取りは
  スレッドで実行）、表示上限で切り、条件データを並行取得して一覧を描く。切り替え UI と
  無効指定の通知（``#comparison-query-notice``）は帯域外更新で同梱する（2.7, 2.9）。
  生成ごとに釣り場数・失敗数・所要時間をロガー ``app.comparison`` に INFO で記録する
- ``GET /compare/detail``: セル詳細の部分 HTML（詳細パネル ``#comparison-detail`` に差し込む）。
  ``spot_id``・``date``（今日〜3 日後）・``hour``（0〜23）を検証し、釣り場を読み（スレッドで
  実行。比較対象でなくてもよい）、一覧と同じ窓で条件データを 1 回要求して詳細を描く（3.6）。
  釣り場がなければ 404、日時が不正なら 422、釣り場の読み取りに失敗したら 500 の部分 HTML。
  条件データの取得失敗は一覧の失敗行と同じ文言を詳細パネルに出す（7.4）
- 依存はすべて差し替えられる: ``get_clock``（既定 ``app.core.time.now_jst``）、
  ``get_comparison_config``、``get_conditions_service``、``get_session``
  （``app.dependency_overrides``）

「今日」は要求ごとに ``today_in_jst(clock())`` で求める。
"""

import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from datetime import time as dt_time
from typing import Annotated, Any, Final

import anyio.to_thread
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.comparison.config import ComparisonConfig, get_comparison_config
from app.comparison.fetcher import ConditionsProvider, SpotFetchResult, fetch_conditions_for_spots
from app.comparison.grid_builder import build_detail, build_grid
from app.comparison.query import (
    ComparisonQuery,
    DateOption,
    ParsedQuery,
    RangeKey,
    StepHours,
    date_label_ja,
    date_options,
    parse_comparison_query,
    to_query_string,
    today_in_jst,
)
from app.conditions.dependencies import get_conditions_service
from app.core.db import get_session
from app.core.templating import templates
from app.core.time import JST, now_jst
from app.spots import service as spot_service

logger = logging.getLogger("app.comparison")

router = APIRouter()

Clock = Callable[[], datetime]

PAGE_PATH: Final[str] = "/compare"
GRID_PATH: Final[str] = "/compare/grid"
# セル詳細の部分 HTML。一覧のセルのボタンが hx-get で要求する（3.6）
DETAIL_PATH: Final[str] = "/compare/detail"

# 枠の URL の指定が無効だったことを一覧の要求に伝える引数（``notice=invalid``）。
# 枠は正規化済みクエリで一覧を読むため、一覧側では無効だったことがわからない。枠はこの引数を
# ``hx-vals`` で最初の読み込みにだけ付け、一覧の応答（帯域外更新）が通知を消さないようにする
NOTICE_PARAM: Final[str] = "notice"
NOTICE_INVALID: Final[str] = "invalid"

# 釣り場の読み取りに失敗したときの一覧の部分 HTML（500）の文言
GRID_LOAD_FAILED_MESSAGE: Final[str] = "一覧を読み込めませんでした"

# 不正なクエリを既定値に置き換えたときの通知（2.9）
INVALID_QUERY_MESSAGE: Final[str] = (
    "指定された日付（または表示設定）が無効だったため既定の表示にしています"
)

# セル詳細の部分 HTML（404 / 422 / 500）の文言
DETAIL_NOT_FOUND_MESSAGE: Final[str] = "釣り場が見つかりません"
DETAIL_INVALID_MESSAGE: Final[str] = "指定された日時は表示できません"
DETAIL_LOAD_FAILED_MESSAGE: Final[str] = "詳細を読み込めませんでした"

# 詳細の引数の形式（半角数字だけ。符号・空白・全角数字は不正）
_DIGITS: Final[re.Pattern[str]] = re.compile(r"[0-9]{1,9}", re.ASCII)
_MAX_HOUR: Final[int] = 23

STEP_LABELS_JA: Final[Mapping[StepHours, str]] = {1: "1 時間ごと", 3: "3 時間ごと"}
RANGE_LABELS_JA: Final[Mapping[RangeKey, str]] = {"all": "終日", "day": "日中"}


def get_clock() -> Clock:
    """FastAPI 依存。現在時刻（Asia/Tokyo の aware datetime）を返す時計。テストで差し替える。"""
    return now_jst


ClockDep = Annotated[Clock, Depends(get_clock)]
SessionDep = Annotated[Session, Depends(get_session)]
ConfigDep = Annotated[ComparisonConfig, Depends(get_comparison_config)]
ConditionsDep = Annotated[ConditionsProvider, Depends(get_conditions_service)]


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


# --- 一覧 --------------------------------------------------------------------------


def _grid_response(
    request: Request, context: dict[str, Any], status_code: int = 200
) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "comparison/partials/grid.html", context, status_code=status_code
    )


@router.get(GRID_PATH, response_class=HTMLResponse)
async def grid(
    request: Request,
    session: SessionDep,
    clock: ClockDep,
    config: ConfigDep,
    conditions: ConditionsDep,
) -> HTMLResponse:
    """一覧の部分 HTML（1.1, 1.3, 1.4, 2.3〜2.5, 2.7, 2.9, 4.5, 10.1, 11.3）。

    クエリ解析 → 比較対象の取得（スレッドで実行）→ 表示上限の適用 → 条件データの並行取得
    → 一覧の組み立て → 描画。切り替え UI と無効指定の通知は帯域外更新で同梱する。
    潮位で並べ替える引数は持たない（4.5）。釣り場の読み取りに失敗したら 500 の部分 HTML。
    """
    started = time.perf_counter()
    now = clock()
    today = today_in_jst(now)
    parsed = parse_comparison_query(request.query_params, today)
    invalid = bool(parsed.invalid_fields) or (
        request.query_params.get(NOTICE_PARAM) == NOTICE_INVALID
    )
    context: dict[str, Any] = {
        "controls": build_controls(parsed.query, date_options(today)),
        "invalid_query_message": INVALID_QUERY_MESSAGE if invalid else None,
        "date_label": date_label_ja(parsed.query.date),
        "grid": None,
        "error_message": None,
        "detail_path": DETAIL_PATH,
    }

    try:
        targets = await anyio.to_thread.run_sync(spot_service.list_comparison_targets, session)
    except SQLAlchemyError:
        logger.exception("failed to read comparison targets")
        context["error_message"] = GRID_LOAD_FAILED_MESSAGE
        return _grid_response(request, context, status_code=500)

    max_spots = config.display.max_spots
    visible = targets[:max_spots]
    hidden_spot_count = len(targets) - len(visible)
    results: list[SpotFetchResult] = []
    if visible:  # 比較対象 0 件なら条件データを要求しない（1.3）
        results = await fetch_conditions_for_spots(
            conditions, visible, today, config.fetch.max_concurrent_spots
        )
    context["grid"] = build_grid(parsed, today, results, hidden_spot_count, config, now)

    failed_count = sum(1 for result in results if result.conditions is None)
    logger.info(
        "comparison grid generated: spots=%d failed=%d hidden=%d elapsed_ms=%.1f",
        len(visible),
        failed_count,
        hidden_spot_count,
        (time.perf_counter() - started) * 1000,
    )
    return _grid_response(request, context)


# --- セル詳細 ----------------------------------------------------------------------


def _detail_response(
    request: Request, context: dict[str, Any], status_code: int = 200
) -> HTMLResponse:
    full: dict[str, Any] = {"detail": None, "error_message": None, **context}
    return templates.TemplateResponse(
        request, "comparison/partials/detail.html", full, status_code=status_code
    )


def _parse_digits(raw: str | None) -> int | None:
    if raw is None or _DIGITS.fullmatch(raw) is None:
        return None
    return int(raw)


@router.get(DETAIL_PATH, response_class=HTMLResponse)
async def detail(
    request: Request,
    session: SessionDep,
    clock: ClockDep,
    config: ConfigDep,
    conditions: ConditionsDep,
) -> HTMLResponse:
    """セル詳細の部分 HTML（3.6, 4.1, 6.1, 6.3, 6.4）。

    日付（今日〜3 日後）と時刻（0〜23）を検証 → 釣り場の取得（スレッドで実行）→ 一覧と
    同じ窓で条件データを 1 回要求 → 詳細の組み立て → 描画。
    """
    params = request.query_params
    today = today_in_jst(clock())
    raw_date = params.get("date", "")
    parsed = parse_comparison_query({"date": raw_date}, today)
    hour = _parse_digits(params.get("hour"))
    if "date" in parsed.invalid_fields or hour is None or hour > _MAX_HOUR:
        return _detail_response(request, {"error_message": DETAIL_INVALID_MESSAGE}, status_code=422)

    spot_id = _parse_digits(params.get("spot_id"))
    if spot_id is None:
        return _detail_response(
            request, {"error_message": DETAIL_NOT_FOUND_MESSAGE}, status_code=404
        )
    try:
        spot = await anyio.to_thread.run_sync(spot_service.get_spot, session, spot_id)
    except SQLAlchemyError:
        logger.exception("failed to read spot id=%s for detail", spot_id)
        return _detail_response(
            request, {"error_message": DETAIL_LOAD_FAILED_MESSAGE}, status_code=500
        )
    if spot is None:
        return _detail_response(
            request, {"error_message": DETAIL_NOT_FOUND_MESSAGE}, status_code=404
        )

    # 一覧と同じ窓（今日〜3 日後）で 1 回だけ要求する（キャッシュに命中させる）。失敗の扱いも
    # 一覧の行と同じ（ConditionsQueryError と想定外の例外は失敗メッセージにする、7.4）
    (result,) = await fetch_conditions_for_spots(conditions, [spot], today, 1)
    if result.conditions is None:
        return _detail_response(request, {"error_message": result.error_message})

    at = datetime.combine(parsed.query.date, dt_time(hour), tzinfo=JST)
    return _detail_response(request, {"detail": build_detail(spot, result.conditions, at, config)})
