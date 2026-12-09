"""釣り場の画面と htmx 部分更新（非公開）。

router はビジネス判断を持たず、入力を受け取り ``app.spots.service`` を呼んでテンプレートに渡す。
ORM（``app.spots.orm``）は import しない。画面は ``app.core.templating.templates`` で描画する。
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.templating import templates
from app.spots import service
from app.spots.models import SpotDTO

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
