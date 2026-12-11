"""Open-Meteo の気象予報（Forecast）・海洋予報（Marine）の取得クライアント。

- HTTP 取得だけを行い、応答本文のテキストをそのまま返す（パース・キャッシュはしない）
- 気象予報・海洋予報とも、全変数を 1 回の呼び出しで取得する（要件 2.2）
- 単位は m/s（風速）、時刻は Asia/Tokyo、期間は ``start_date`` / ``end_date`` で指定する
- タイムアウトは ``settings.http_timeout_s``（10 秒以内、要件 8.3）。リトライしない
  （非商用無料枠の利用上限に配慮）。``User-Agent`` を付与する
- 失敗は ``SourceFetchError`` に変換する: 429 → ``rate_limited``、その他の非 200 →
  ``http_status``、``httpx.TimeoutException`` → ``timeout``、``httpx.TransportError`` → ``network``
- httpx の ``AsyncClient`` は注入される（テストでは respx でモックする。要件 10.4）
"""

from datetime import date
from typing import Final

import httpx

from app.conditions.clients.errors import SourceFetchError
from app.conditions.settings import ConditionsSettings

TIMEZONE: Final[str] = "Asia/Tokyo"

# 気象予報の時間別変数（風速・風向・最大瞬間風速・降水量・天気コード。要件 2.1）
FORECAST_HOURLY_VARIABLES: Final[tuple[str, ...]] = (
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "precipitation",
    "weather_code",
)

# 海洋予報の時間別変数（波・うねり・海面高度。要件 3.1、5.1）
MARINE_HOURLY_VARIABLES: Final[tuple[str, ...]] = (
    "wave_height",
    "wave_direction",
    "wave_period",
    "swell_wave_height",
    "swell_wave_direction",
    "swell_wave_period",
    "sea_level_height_msl",
)


class OpenMeteoClient:
    """Open-Meteo の Forecast / Marine API から応答本文を取得する。"""

    def __init__(self, http: httpx.AsyncClient, settings: ConditionsSettings) -> None:
        self._http = http
        self._settings = settings

    async def fetch_forecast(self, lat: float, lon: float, start: date, end: date) -> str:
        """気象予報の応答本文（JSON テキスト）を取得する。失敗は ``SourceFetchError``。"""
        params: dict[str, str | float] = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(FORECAST_HOURLY_VARIABLES),
            "wind_speed_unit": "ms",
            "timezone": TIMEZONE,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        return await self._get(self._settings.forecast_base_url, params)

    async def fetch_marine(self, lat: float, lon: float, start: date, end: date) -> str:
        """海洋予報の応答本文（JSON テキスト）を取得する。失敗は ``SourceFetchError``。"""
        params: dict[str, str | float] = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(MARINE_HOURLY_VARIABLES),
            "timezone": TIMEZONE,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        return await self._get(self._settings.marine_base_url, params)

    async def _get(self, url: str, params: dict[str, str | float]) -> str:
        try:
            response = await self._http.get(
                url,
                params=params,
                headers={"User-Agent": self._settings.user_agent},
                timeout=httpx.Timeout(self._settings.http_timeout_s),
            )
        except httpx.TimeoutException as exc:
            raise SourceFetchError("timeout") from exc
        except httpx.TransportError as exc:
            raise SourceFetchError("network") from exc

        if response.status_code == 429:
            raise SourceFetchError("rate_limited", response.status_code)
        if response.status_code != 200:
            raise SourceFetchError("http_status", response.status_code)
        return response.text
