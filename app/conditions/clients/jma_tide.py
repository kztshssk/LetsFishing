"""気象庁「潮位表」テキストファイル（年・地点ごと）の取得クライアント。

- HTTP 取得だけを行い、応答本文のテキストを返す（パース・キャッシュはしない）
- URL は ``{settings.jma_tide_base_url}/{year}/{station_code}.txt``
- 本文は ASCII として復号する（不正バイトは U+FFFD に置換。応答ヘッダの charset は見ない）
- 掲載のない地点・年は 404 になるため、404 は例外にせず ``None``（存在しない）を返す
  （要件 4.4 のフォールバック契機、7.5 の否定キャッシュの対象）
- タイムアウトは ``settings.http_timeout_s``（10 秒以内、要件 8.3）。リトライしない。
  ``User-Agent`` を付与する
- 失敗は ``SourceFetchError`` に変換する: 429 → ``rate_limited``、404 以外の非 200 →
  ``http_status``、``httpx.TimeoutException`` → ``timeout``、``httpx.TransportError`` → ``network``
- httpx の ``AsyncClient`` は注入される（テストでは respx でモックする。要件 10.4）
"""

import httpx

from app.conditions.clients.errors import SourceFetchError
from app.conditions.settings import ConditionsSettings


class JmaTideTableClient:
    """気象庁の潮位表テキスト（1 地点・1 年分）を取得する。"""

    def __init__(self, http: httpx.AsyncClient, settings: ConditionsSettings) -> None:
        self._http = http
        self._settings = settings

    def _url(self, station_code: str, year: int) -> str:
        """潮位表ファイルの URL を組み立てる。"""
        base = self._settings.jma_tide_base_url.rstrip("/")
        return f"{base}/{year}/{station_code}.txt"

    async def fetch_year(self, station_code: str, year: int) -> str | None:
        """潮位表の本文を取得する。404 は ``None``、その他の失敗は ``SourceFetchError``。"""
        try:
            response = await self._http.get(
                self._url(station_code, year),
                headers={"User-Agent": self._settings.user_agent},
                timeout=httpx.Timeout(self._settings.http_timeout_s),
            )
        except httpx.TimeoutException as exc:
            raise SourceFetchError("timeout") from exc
        except httpx.TransportError as exc:
            raise SourceFetchError("network") from exc

        if response.status_code == 404:
            return None
        if response.status_code == 429:
            raise SourceFetchError("rate_limited", response.status_code)
        if response.status_code != 200:
            raise SourceFetchError("http_status", response.status_code)
        return response.content.decode("ascii", errors="replace")
