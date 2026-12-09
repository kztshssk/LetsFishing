"""釣り場の画面と htmx 部分更新（非公開）。

router はビジネス判断を持たず、入力を受け取り ``app.spots.service`` を呼んでテンプレートに渡す。
ORM（``app.spots.orm``）は import しない。画面は ``app.core.templating.templates`` で描画する。
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.templating import templates
from app.spots import service
from app.spots.models import SpotDTO, SpotType
from app.spots.schemas import MEMO_MAX_LEN, NAME_MAX_LEN, SpotInput, parse_spot_form

logger = logging.getLogger(__name__)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]

# 一覧画面の通知。クエリ ``notice`` はこの固定キーだけを解釈し、それ以外の値は無視する
# （任意の文字列をそのまま表示しない）
NOTICE_MESSAGES: dict[str, str] = {
    "created": "釣り場を登録しました。",
    "updated": "釣り場を更新しました。",
    "deleted": "釣り場を削除しました。",
    "not_found": "釣り場が見つかりませんでした（他の利用者が削除した可能性があります）。",
}


def edit_url(spot_id: int) -> str:
    """編集画面の URL（API Contract: ``GET /spots/{spot_id}/edit``）。"""
    return f"/spots/{spot_id}/edit"


def to_map_spot(spot: SpotDTO) -> dict[str, Any]:
    """一覧用地図（``SpotMap.initSpotListMap``）に渡す釣り場1件分のデータ。"""
    return {
        "id": spot.id,
        "name": spot.name,
        "lat": spot.lat,
        "lon": spot.lon,
        "spot_type_label": spot.spot_type.label_ja,
        "sea_bearing_deg": spot.sea_bearing_deg,
        "edit_url": edit_url(spot.id),
    }


@router.get("/spots", response_class=HTMLResponse)
def list_page(request: Request, session: SessionDep, notice: str | None = None) -> HTMLResponse:
    """釣り場一覧（表＋地図、空状態、通知）。毎回データベースから読み直す（4.1, 4.2, 4.4, 4.6）。"""
    spots = service.list_spots(session)
    return templates.TemplateResponse(
        request,
        "spots/list.html",
        {
            "spots": spots,
            "map_spots": [to_map_spot(spot) for spot in spots],
            "notice_message": NOTICE_MESSAGES.get(notice or ""),
        },
    )


# --- 新規登録・編集フォーム（1.3〜1.8, 2.2, 2.9, 3.2, 5.1〜5.5） ---------------------------

# フォームの入力欄（name 属性）。再表示時はこの値を文字列のまま保持する（2.9）
FORM_TEXT_FIELDS: tuple[str, ...] = (
    "name",
    "lat",
    "lon",
    "spot_type",
    "sea_bearing_deg",
    "memo",
    "tide_station_override",
)
CHECKBOX_FIELD = "is_comparison_target"

MSG_DUPLICATE_NAME = "同じ名前の釣り場が既に登録されています。別の名前を入力してください"
MSG_SAVE_FAILED = "保存できませんでした。時間をおいて再度お試しください"
MSG_SPOT_NOT_FOUND = "釣り場が見つかりません"

FormValues = dict[str, Any]


def new_form_values() -> FormValues:
    """新規画面の初期値。比較対象はチェック済み（1.5）。"""
    values: FormValues = dict.fromkeys(FORM_TEXT_FIELDS, "")
    values[CHECKBOX_FIELD] = True
    return values


def spot_form_values(spot: SpotDTO) -> FormValues:
    """編集画面の初期値（現在値、5.1）。"""
    return {
        "name": spot.name,
        "lat": str(spot.lat),
        "lon": str(spot.lon),
        "spot_type": spot.spot_type.value,
        "sea_bearing_deg": str(spot.sea_bearing_deg),
        "memo": spot.memo or "",
        CHECKBOX_FIELD: spot.is_comparison_target,
        "tide_station_override": spot.tide_station_override or "",
    }


async def read_form(request: Request) -> dict[str, str]:
    """送信されたフォームを「フィールド名 → 文字列」にする（ファイルなど文字列以外は無視）。"""
    form = await request.form()
    return {key: value for key, value in form.items() if isinstance(value, str)}


FormDep = Annotated[dict[str, str], Depends(read_form)]


def submitted_values(form: dict[str, str]) -> FormValues:
    """送信値を再表示用に保持する（入力のまま。チェックボックスは値の有無）。"""
    values: FormValues = {field: form.get(field, "") for field in FORM_TEXT_FIELDS}
    values[CHECKBOX_FIELD] = bool(form.get(CHECKBOX_FIELD))
    return values


def render_form(
    request: Request,
    *,
    values: FormValues,
    spot_id: int | None = None,
    errors: dict[str, str] | None = None,
    form_error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """新規・編集共通のフォーム画面（``spots/form.html``）を描画する。"""
    return templates.TemplateResponse(
        request,
        "spots/form.html",
        {
            "spot_id": spot_id,
            "action": "/spots" if spot_id is None else f"/spots/{spot_id}",
            "values": values,
            "errors": errors or {},
            "form_error": form_error,
            "spot_types": list(SpotType),
            "name_max_len": NAME_MAX_LEN,
            "memo_max_len": MEMO_MAX_LEN,
        },
        status_code=status_code,
    )


def render_spot_not_found(request: Request) -> HTMLResponse:
    """存在しない釣り場の 404 画面（共通の 404 画面を「釣り場が見つかりません」で描画、5.4）。"""
    return templates.TemplateResponse(
        request,
        "errors/not_found.html",
        {"message": MSG_SPOT_NOT_FOUND},
        status_code=404,
    )


def save_spot_form(
    request: Request, session: Session, form: dict[str, str], spot_id: int | None
) -> Response:
    """フォームを検証して登録・更新し、成功なら一覧へ、失敗ならフォームを再表示する。"""
    values = submitted_values(form)
    parsed = parse_spot_form(form)
    if not isinstance(parsed, SpotInput):
        return render_form(request, values=values, spot_id=spot_id, errors=parsed, status_code=422)

    try:
        if spot_id is None:
            service.create_spot(session, parsed)
        else:
            service.update_spot(session, spot_id, parsed)
    except service.DuplicateSpotNameError:
        return render_form(
            request,
            values=values,
            spot_id=spot_id,
            errors={"name": MSG_DUPLICATE_NAME},
            status_code=422,
        )
    except service.SpotNotFoundError:
        return render_spot_not_found(request)
    except SQLAlchemyError:
        # サービスがロールバック済み。原因はログに残し、入力値を保持して再表示する（1.8）
        logger.exception("釣り場の保存に失敗しました（spot_id=%s）", spot_id)
        return render_form(
            request, values=values, spot_id=spot_id, form_error=MSG_SAVE_FAILED, status_code=500
        )

    notice = "created" if spot_id is None else "updated"
    return RedirectResponse(f"/spots?notice={notice}", status_code=303)


@router.get("/spots/new", response_class=HTMLResponse)
def new_page(request: Request) -> HTMLResponse:
    """新規登録画面（比較対象はチェック済み、1.5）。"""
    return render_form(request, values=new_form_values())


@router.post("/spots")
def create(request: Request, session: SessionDep, form: FormDep) -> Response:
    """登録。成功なら 303 で ``/spots?notice=created``（1.3）。"""
    return save_spot_form(request, session, form, spot_id=None)


@router.get("/spots/{spot_id}/edit", response_class=HTMLResponse)
def edit_page(request: Request, session: SessionDep, spot_id: int) -> HTMLResponse:
    """編集画面（現在値、5.1）。存在しなければ 404 画面（5.4）。"""
    spot = service.get_spot(session, spot_id)
    if spot is None:
        return render_spot_not_found(request)
    return render_form(request, values=spot_form_values(spot), spot_id=spot_id)


@router.post("/spots/{spot_id}")
def update(request: Request, session: SessionDep, form: FormDep, spot_id: int) -> Response:
    """更新。成功なら 303 で ``/spots?notice=updated``（5.2, 5.3, 5.5）。"""
    return save_spot_form(request, session, form, spot_id=spot_id)


# --- 一覧での比較対象フラグ切り替えと削除（htmx、4.5, 6.1〜6.4） -------------------------------

# 一覧の再読込先。htmx はレスポンスヘッダー ``HX-Redirect`` を受けるとこの URL へ遷移する
LIST_URL_DELETED = "/spots?notice=deleted"
LIST_URL_NOT_FOUND = "/spots?notice=not_found"

# 比較対象フラグの目標値（form フィールド ``value``）。「切り替え」ではなく目標値を受ける
COMPARISON_TARGET_VALUES: dict[str, bool] = {"true": True, "false": False}

MSG_INVALID_COMPARISON_VALUE = "比較対象フラグの値が不正です"
MSG_OPERATION_FAILED = "処理できませんでした。時間をおいて再度お試しください"


def hx_redirect(url: str, status_code: int = 200) -> Response:
    """htmx に一覧の再読込を指示する（``HX-Redirect``）。"""
    return Response(status_code=status_code, headers={"HX-Redirect": url})


@router.post("/spots/{spot_id}/comparison-target")
def set_comparison_target(
    request: Request, session: SessionDep, form: FormDep, spot_id: int
) -> Response:
    """比較対象フラグを目標値に保存し、その行の部分 HTML を返す（4.5）。

    対象がなければ 404 + ``HX-Redirect: /spots?notice=not_found``（6.4）。
    """
    value = COMPARISON_TARGET_VALUES.get(form.get("value", ""))
    if value is None:
        return Response(MSG_INVALID_COMPARISON_VALUE, status_code=422, media_type="text/plain")
    try:
        spot = service.set_comparison_target(session, spot_id, value)
    except service.SpotNotFoundError:
        return hx_redirect(LIST_URL_NOT_FOUND, status_code=404)
    except SQLAlchemyError:
        # サービスがロールバック済み。原因はログに残し、共通の 500 応答を返す
        logger.exception("比較対象フラグの保存に失敗しました（spot_id=%s）", spot_id)
        return Response(MSG_OPERATION_FAILED, status_code=500, media_type="text/plain")
    return templates.TemplateResponse(request, "spots/partials/spot_row.html", {"spot": spot})


@router.delete("/spots/{spot_id}")
def delete(session: SessionDep, spot_id: int) -> Response:
    """削除して一覧を再読込させる（6.2）。対象がなければ ``notice=not_found`` で再読込（6.4）。

    確認と取り消し（6.1, 6.3）は削除ボタンの ``hx-confirm`` がクライアント側で行う。
    """
    try:
        service.delete_spot(session, spot_id)
    except service.SpotNotFoundError:
        return hx_redirect(LIST_URL_NOT_FOUND)
    except SQLAlchemyError:
        logger.exception("釣り場の削除に失敗しました（spot_id=%s）", spot_id)
        return Response(MSG_OPERATION_FAILED, status_code=500, media_type="text/plain")
    return hx_redirect(LIST_URL_DELETED)
