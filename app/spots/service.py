"""釣り場サービス（釣り場の唯一の書き込み経路と、他機能向けの読み取り口）。

他機能が使ってよいのは読み取り関数 ``list_spots`` / ``list_comparison_targets`` /
``get_spot`` だけ。返り値は常に ``SpotDTO`` で、``SpotRecord``（ORM）を外へ返さない（7.1, 7.7）。
読み取りは毎回データベースから行い、キャッシュしない（4.6）。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.spots.models import SpotDTO
from app.spots.orm import SpotRecord


def _to_dto(record: SpotRecord) -> SpotDTO:
    """ORM レコードを ORM と切り離された読み取り専用の DTO に変換する（7.7）。

    メモ・観測地点コードは保存値のまま返す（なしは ``None``。7.6）。
    """
    return SpotDTO(
        id=record.id,
        name=record.name,
        lat=record.lat,
        lon=record.lon,
        spot_type=record.spot_type,
        sea_bearing_deg=record.sea_bearing_deg,
        memo=record.memo,
        is_comparison_target=record.is_comparison_target,
        tide_station_override=record.tide_station_override,
    )


# --- 公開（他機能が使ってよい読み取り関数） ---


def list_spots(session: Session) -> list[SpotDTO]:
    """全釣り場を ``name`` の昇順（SQLite の既定照合順）で返す（4.1, 7.1）。"""
    records = session.scalars(select(SpotRecord).order_by(SpotRecord.name))
    return [_to_dto(record) for record in records]


def list_comparison_targets(session: Session) -> list[SpotDTO]:
    """比較対象フラグが有効な釣り場だけを ``list_spots`` と同じ順序で返す（7.2）。"""
    records = session.scalars(
        select(SpotRecord)
        .where(SpotRecord.is_comparison_target.is_(True))
        .order_by(SpotRecord.name)
    )
    return [_to_dto(record) for record in records]


def get_spot(session: Session, spot_id: int) -> SpotDTO | None:
    """識別子で1件取得する。存在しなければ例外ではなく ``None`` を返す（7.3, 7.4）。"""
    record = session.get(SpotRecord, spot_id)
    if record is None:
        return None
    return _to_dto(record)
