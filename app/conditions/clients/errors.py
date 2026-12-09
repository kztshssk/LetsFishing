"""外部ソースの取得失敗を表すエラー。"""

from typing import Literal, get_args

FetchErrorKind = Literal["timeout", "rate_limited", "http_status", "network"]

# 取得失敗の種別: タイムアウト、利用上限（429）、その他の HTTP ステータス、通信失敗
FETCH_ERROR_KINDS: tuple[FetchErrorKind, ...] = get_args(FetchErrorKind)


class SourceFetchError(Exception):
    """外部ソースの取得に失敗した。

    ``kind`` は失敗の種別、``status_code`` は HTTP 応答を受け取った場合のステータスコード
    （タイムアウト・通信失敗では ``None``）。
    """

    kind: FetchErrorKind
    status_code: int | None

    def __init__(self, kind: FetchErrorKind, status_code: int | None = None) -> None:
        if kind not in FETCH_ERROR_KINDS:
            raise ValueError(f"unknown fetch error kind: {kind!r}")
        self.kind = kind
        self.status_code = status_code
        message = kind if status_code is None else f"{kind} ({status_code})"
        super().__init__(message)
