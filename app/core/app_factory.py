"""アプリファクトリ。設定と機能モジュールの一覧から FastAPI アプリを組み立てる。

- ``create_app`` の先頭で ``configure_logging()`` を呼ぶ
- エンジン・セッションファクトリ・レイアウト文脈を ``app.state`` に保持する
  （``engine`` / ``session_factory`` / ``layout``）
- ``/static/core`` と各機能の静的ディレクトリを公開し、各機能のルーターを登録する
- lifespan: 開始時に ``init_db`` → 各機能の ``startup_hooks``（機能順・登録順）。
  終了時に各機能の ``shutdown_hooks``（機能の逆順、機能内は登録順）。規則は ``app.core.features``
- ``GET /`` は釣り場一覧 ``/spots`` へリダイレクトする。未定義パスは HTML 要求なら共通レイアウトの
  404 画面、それ以外は JSON を返す
- 認証・セッションのミドルウェアは追加しない
"""

import inspect
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings
from app.core.db import build_engine, build_session_factory, init_db
from app.core.features import FeatureModule, ShutdownHook, StartupHook
from app.core.layout import build_layout_context
from app.core.logging_config import configure_logging
from app.core.templating import templates

logger = logging.getLogger(__name__)

CORE_STATIC_DIR: Path = Path(__file__).resolve().parent / "static"
CORE_STATIC_URL = "/static/core"
CORE_STATIC_NAME = "core-static"
TOP_REDIRECT_URL = "/spots"


async def _call_hook(hook: StartupHook | ShutdownHook, app: FastAPI) -> None:
    result = hook(app)
    if inspect.isawaitable(result):
        await result


async def _run_shutdown_hooks(app: FastAPI, features: Sequence[FeatureModule]) -> None:
    """``features`` の逆順に終了フックを実行する。失敗はログに記録し、残りを続行する。"""
    for feature in reversed(features):
        for hook in feature.shutdown_hooks:
            try:
                await _call_hook(hook, app)
            except Exception:
                logger.exception("shutdown hook failed: feature=%s hook=%r", feature.name, hook)


def _build_lifespan(
    features: tuple[FeatureModule, ...],
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = app.state.engine
        try:
            init_db(engine)
            started: list[FeatureModule] = []
            for feature in features:
                try:
                    for hook in feature.startup_hooks:
                        await _call_hook(hook, app)
                except Exception:
                    logger.exception("startup hook failed: feature=%s", feature.name)
                    # 起動フックが完了済みの機能だけを逆順に後始末してから再送出する
                    await _run_shutdown_hooks(app, started)
                    raise
                started.append(feature)

            yield

            await _run_shutdown_hooks(app, features)
        finally:
            engine.dispose()

    return lifespan


async def _not_found_aware_handler(request: Request, exc: Exception) -> Response:
    """404 かつ HTML 要求なら共通レイアウトの 404 画面、それ以外は FastAPI 既定の処理。

    ``StarletteHTTPException`` に登録する。Starlette の型に合わせて引数は ``Exception`` で受ける。
    """
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(
            request, "errors/not_found.html", status_code=404, headers=exc.headers
        )
    return await http_exception_handler(request, exc)


def create_app(
    settings: Settings | None = None,
    features: Sequence[FeatureModule] = (),
) -> FastAPI:
    """設定と機能モジュールの一覧からアプリを組み立てる。

    機能名（``FeatureModule.name``）が重複していれば ``ValueError``。
    """
    configure_logging()
    settings = settings if settings is not None else Settings()
    features = tuple(features)

    seen: set[str] = set()
    for feature in features:
        if feature.name in seen:
            raise ValueError(f"duplicate feature name: {feature.name!r}")
        seen.add(feature.name)

    app = FastAPI(title=settings.app_name, lifespan=_build_lifespan(features))

    engine = build_engine(settings)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = build_session_factory(engine)
    app.state.layout = build_layout_context(
        settings.app_name,
        (item for feature in features for item in feature.nav_items),
        (entry for feature in features for entry in feature.attributions),
    )

    app.mount(CORE_STATIC_URL, StaticFiles(directory=CORE_STATIC_DIR), name=CORE_STATIC_NAME)
    for feature in features:
        for mount in feature.static_mounts:
            app.mount(mount.url_path, StaticFiles(directory=mount.directory), name=mount.name)

    @app.get("/", include_in_schema=False)
    def top() -> RedirectResponse:
        return RedirectResponse(TOP_REDIRECT_URL)

    for feature in features:
        for router in feature.routers:
            app.include_router(router)

    app.add_exception_handler(StarletteHTTPException, _not_found_aware_handler)
    return app
