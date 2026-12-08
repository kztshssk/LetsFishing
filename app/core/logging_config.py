"""ロギング設定。``app`` ロガー（``app.*`` の親）を INFO レベルで標準エラー出力へ出す。

各モジュールは ``logging.getLogger(__name__)`` を使い、独自にハンドラを設定しない。
アクセスログは uvicorn に任せる。
"""

import logging
import sys

APP_LOGGER_NAME = "app"
_HANDLER_NAME = "letsfishing-app-stderr"
_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    """``app`` ロガーに stderr ハンドラを1つだけ設定する（複数回呼んでも重複しない）。"""
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if any(handler.get_name() == _HANDLER_NAME for handler in logger.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(handler)
