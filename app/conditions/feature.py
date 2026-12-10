"""条件データ機能の登録データ（``CONDITIONS_FEATURE``）。``app/main.py`` だけがインポートする。

- ``app.conditions.orm`` をインポートしてキャッシュテーブル 2 つを ``Base.metadata`` に登録する
  （lifespan の ``init_db`` が 1 回の ``create_all`` でテーブルを作れるようにするため。要件 7.7）
- 画面・ルーター・静的ファイル・ナビ・追加出典は持たない
- 起動フック ``init_conditions_service``: 設定 → 地点マスタ（ローカル CSV）→ アプリ単位の
  httpx ``AsyncClient`` → ``ConditionsCache(app.state.session_factory)`` → 各クライアント →
  ``ConditionsService`` を組み立て、``app.state.conditions_service`` /
  ``app.state.conditions_http_client`` に置く。外部には接続しない。設定値・地点マスタの不正は
  例外となりアプリ起動を止める
- 終了フック ``close_conditions_service``: httpx クライアントを閉じる（未作成なら何もしない）
- モジュール大域のシングルトンや共有クライアントは持たない（アプリごとに 1 つ）
"""

from typing import Final

import httpx
from fastapi import FastAPI

import app.conditions.orm  # noqa: F401  （キャッシュテーブルを Base.metadata に登録する）
from app.conditions.cache import ConditionsCache
from app.conditions.clients.jma_tide import JmaTideTableClient
from app.conditions.clients.open_meteo import OpenMeteoClient
from app.conditions.service import ConditionsService
from app.conditions.settings import load_conditions_settings
from app.conditions.stations import TideStationRegistry
from app.core.features import FeatureModule


async def init_conditions_service(app: FastAPI) -> None:
    """本番用の依存を組み立て、サービスを ``app.state.conditions_service`` に置く。"""
    settings = load_conditions_settings()
    stations = TideStationRegistry.from_csv(
        settings.station_master_path, settings.station_max_distance_km
    )
    cache = ConditionsCache(app.state.session_factory)
    http = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.http_timeout_s),
        headers={"User-Agent": settings.user_agent},
    )
    try:
        service = ConditionsService(
            settings=settings,
            cache=cache,
            open_meteo=OpenMeteoClient(http, settings),
            jma=JmaTideTableClient(http, settings),
            stations=stations,
        )
    except BaseException:
        # 起動に失敗した機能の終了フックは呼ばれないため、ここでクライアントを閉じる
        await http.aclose()
        raise
    app.state.conditions_http_client = http
    app.state.conditions_service = service


async def close_conditions_service(app: FastAPI) -> None:
    """起動フックが作った httpx クライアントを閉じる（未作成なら何もしない）。"""
    http: httpx.AsyncClient | None = getattr(app.state, "conditions_http_client", None)
    if http is not None:
        await http.aclose()


CONDITIONS_FEATURE: Final[FeatureModule] = FeatureModule(
    name="conditions",
    startup_hooks=(init_conditions_service,),
    shutdown_hooks=(close_conditions_service,),
)
