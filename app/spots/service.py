"""釣り場サービス（釣り場の唯一の書き込み経路と、他機能向けの読み取り口）。

他機能が使ってよいのは読み取り関数 ``list_spots`` / ``list_comparison_targets`` /
``get_spot`` だけ。返り値は常に ``SpotDTO`` で、``SpotRecord``（ORM）を外へ返さない（7.1, 7.7）。
読み取りは毎回データベースから行い、キャッシュしない（4.6）。

書き込み関数 ``create_spot`` / ``update_spot`` / ``set_comparison_target`` / ``delete_spot`` は
spots 内部（SpotsRouter）専用。1呼び出し＝1トランザクションで、成功時に commit、例外時に
rollback する。データベース障害（``SQLAlchemyError``）は変換せずにそのまま送出する。
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import time as core_time  # now_jst() をテストで差し替えられるようモジュール経由で呼ぶ
from app.spots.models import SpotDTO
from app.spots.orm import SpotRecord
from app.spots.schemas import SpotInput


class SpotRegistryError(Exception):
    """釣り場サービスの業務エラーの基底。"""


class SpotNotFoundError(SpotRegistryError):
    """更新・フラグ設定・削除の対象が存在しない（5.4, 6.4）。"""

    def __init__(self, spot_id: int) -> None:
        super().__init__(f"spot not found: id={spot_id}")
        self.spot_id = spot_id


class DuplicateSpotNameError(SpotRegistryError):
    """同じ名前の別の釣り場が既に存在する（2.2, 5.5）。"""

    def __init__(self, name: str) -> None:
        super().__init__(f"duplicate spot name: {name!r}")
        self.name = name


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


# --- spots 内部（SpotsRouter 専用の書き込み関数） ---


def _run_in_transaction[T](session: Session, work: Callable[[], T]) -> T:
    """``work`` を1トランザクションとして実行する。

    成功時に commit、例外時に rollback して再送出する。
    """
    try:
        result = work()
        session.commit()
    except BaseException:
        session.rollback()
        raise
    return result


def _name_taken(session: Session, name: str, exclude_id: int | None = None) -> bool:
    """同じ名前（``SpotInput`` で strip 済み）の、``exclude_id`` 以外の釣り場があるか。

    2.2, 5.5（編集中の釣り場自身は ``exclude_id`` で除外する）。
    """
    stmt = select(SpotRecord.id).where(SpotRecord.name == name)
    if exclude_id is not None:
        stmt = stmt.where(SpotRecord.id != exclude_id)
    return session.scalars(stmt.limit(1)).first() is not None


def _is_name_unique_violation(exc: IntegrityError) -> bool:
    """``spots.name`` の UNIQUE 制約違反か。

    SQLite のメッセージ「UNIQUE constraint failed: spots.name」で判定する。
    """
    message = str(exc.orig)
    return "UNIQUE" in message.upper() and "spots.name" in message


def _get_record(session: Session, spot_id: int) -> SpotRecord:
    record = session.get(SpotRecord, spot_id)
    if record is None:
        raise SpotNotFoundError(spot_id)
    return record


def _apply_input(record: SpotRecord, data: SpotInput) -> None:
    record.name = data.name
    record.lat = data.lat
    record.lon = data.lon
    record.spot_type = data.spot_type
    record.sea_bearing_deg = data.sea_bearing_deg
    record.memo = data.memo  # 1.6
    record.is_comparison_target = data.is_comparison_target
    record.tide_station_override = data.tide_station_override  # 1.7。None で上書き解除（5.3）


def _save_with_unique_name(session: Session, name: str, work: Callable[[], SpotDTO]) -> SpotDTO:
    """名前の一意性が関わる書き込みを実行し、同時登録による UNIQUE 違反を重複エラーに変換する。"""
    try:
        return _run_in_transaction(session, work)
    except IntegrityError as exc:
        if _is_name_unique_violation(exc):
            raise DuplicateSpotNameError(name) from exc
        raise


def create_spot(session: Session, data: SpotInput) -> SpotDTO:
    """釣り場を登録する（1.3, 1.6, 1.7）。重複名は ``DuplicateSpotNameError``（2.2）。"""

    def work() -> SpotDTO:
        if _name_taken(session, data.name):
            raise DuplicateSpotNameError(data.name)
        now = core_time.now_jst()
        record = SpotRecord(created_at=now, updated_at=now)
        _apply_input(record, data)
        session.add(record)
        session.flush()
        return _to_dto(record)

    return _save_with_unique_name(session, data.name, work)


def update_spot(session: Session, spot_id: int, data: SpotInput) -> SpotDTO:
    """釣り場を上書き更新する（5.2, 5.3）。

    不在は ``SpotNotFoundError``（5.4）、自分以外との名前重複は ``DuplicateSpotNameError``（5.5）。
    """

    def work() -> SpotDTO:
        record = _get_record(session, spot_id)
        if _name_taken(session, data.name, exclude_id=spot_id):
            raise DuplicateSpotNameError(data.name)
        _apply_input(record, data)
        record.updated_at = core_time.now_jst()
        session.flush()
        return _to_dto(record)

    return _save_with_unique_name(session, data.name, work)


def set_comparison_target(session: Session, spot_id: int, value: bool) -> SpotDTO:
    """比較対象フラグだけを設定する（4.5）。不在は ``SpotNotFoundError``。"""

    def work() -> SpotDTO:
        record = _get_record(session, spot_id)
        record.is_comparison_target = value
        record.updated_at = core_time.now_jst()
        session.flush()
        return _to_dto(record)

    return _run_in_transaction(session, work)


def delete_spot(session: Session, spot_id: int) -> None:
    """釣り場を削除する（6.2）。不在は ``SpotNotFoundError``（6.4）。"""

    def work() -> None:
        session.delete(_get_record(session, spot_id))
        session.flush()

    _run_in_transaction(session, work)
