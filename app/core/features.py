"""機能パッケージをアプリへ組み込むための登録データ型（後続機能の拡張点）。

各機能は ``app/<feature>/feature.py`` で ``<NAME>_FEATURE = FeatureModule(...)`` を定義し、
``app/main.py`` の ``DEFAULT_FEATURES`` に1要素追加するだけで組み込まれる。

フックの実行規則（``app/core/app_factory.py`` の lifespan が実行する）:

- 起動: ``init_db`` の後、機能の並び順・登録順に ``startup_hooks`` を呼ぶ（awaitable なら await）。
  失敗は起動失敗とし、既に起動フックが完了した機能の ``shutdown_hooks`` を逆順に実行してから
  再送出する
- 終了: 機能の逆順に ``shutdown_hooks`` を呼ぶ（awaitable なら await）。失敗はログに記録して続行する
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, FastAPI

from app.core.layout import AttributionEntry, NavItem

# 引数は app。セッションファクトリは app.state.session_factory から得る（session_scope と併用）
StartupHook = Callable[[FastAPI], Awaitable[None] | None]
# 引数は app。HTTP クライアントのクローズなど後始末に使う
ShutdownHook = Callable[[FastAPI], Awaitable[None] | None]


@dataclass(frozen=True)
class StaticMount:
    """機能が公開する静的ファイルディレクトリ。"""

    url_path: str  # 例: "/static/spots"
    directory: Path
    name: str  # 例: "spots-static"（url_for 用）


@dataclass(frozen=True)
class FeatureModule:
    """1機能分の登録データ（ルーター・静的ファイル・ナビ・追加出典・起動/終了フック）。"""

    name: str  # 例: "spots", "conditions"
    routers: tuple[APIRouter, ...] = ()
    static_mounts: tuple[StaticMount, ...] = ()
    nav_items: tuple[NavItem, ...] = ()
    # 追加の出典（必須3件は core が常に表示する。別の key で渡したものだけが追加される）
    attributions: tuple[AttributionEntry, ...] = ()
    startup_hooks: tuple[StartupHook, ...] = ()  # init_db の後、機能順・登録順で実行
    shutdown_hooks: tuple[ShutdownHook, ...] = ()  # lifespan 終了時、機能の逆順で実行
