"""外部取得クライアントのテスト（respx で httpx をモックする。要件 10.4）。

- OpenMeteoClient（タスク 3.1、要件 2.1, 2.2, 3.1, 8.3, 10.4）
  - 気象予報・海洋予報をそれぞれ 1 回の呼び出しで取得し、本文テキストをそのまま返す
  - 送信クエリ（変数一覧、m/s、Asia/Tokyo、開始日・終了日）と User-Agent
  - タイムアウトは設定値、リトライなし（呼び出しは常に 1 回）
  - 429 → rate_limited、その他の非 200 → http_status、タイムアウト → timeout、通信失敗 → network
- JmaTideTableClient（タスク 3.2、要件 4.4, 7.4, 8.3, 10.4）
  - ``{jma_tide_base_url}/{year}/{station_code}.txt`` を 1 回だけ取得し、本文を ASCII で復号して返す
  - 404 は「存在しない」として ``None`` を返す（例外にしない）
  - 429 → rate_limited、その他の非 200 → http_status、タイムアウト → timeout、通信失敗 → network
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date

import httpx
import pytest
import respx

from app.conditions.clients.errors import SourceFetchError
from app.conditions.clients.jma_tide import JmaTideTableClient
from app.conditions.clients.open_meteo import OpenMeteoClient
from app.conditions.settings import ConditionsSettings

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"

LAT = 35.62
LON = 139.78
START = date(2026, 12, 10)
END = date(2026, 12, 13)

FORECAST_HOURLY = "wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code"
MARINE_HOURLY = (
    "wave_height,wave_direction,wave_period,"
    "swell_wave_height,swell_wave_direction,swell_wave_period,sea_level_height_msl"
)

FetchCall = Callable[[OpenMeteoClient], Awaitable[str]]


def _fetch_forecast(client: OpenMeteoClient) -> Awaitable[str]:
    return client.fetch_forecast(LAT, LON, START, END)


def _fetch_marine(client: OpenMeteoClient) -> Awaitable[str]:
    return client.fetch_marine(LAT, LON, START, END)


# 取得先ごとの (URL, 取得関数)
ENDPOINTS = [
    pytest.param(FORECAST_URL, _fetch_forecast, id="forecast"),
    pytest.param(MARINE_URL, _fetch_marine, id="marine"),
]


@pytest.fixture
def settings() -> ConditionsSettings:
    return ConditionsSettings(user_agent="LetsFishing-test/1.0", http_timeout_s=7.5)


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    # 注入される httpx クライアント自体には User-Agent やタイムアウトを設定しない
    # （クライアント側で付与されることを検証するため）
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def client(http_client: httpx.AsyncClient, settings: ConditionsSettings) -> OpenMeteoClient:
    return OpenMeteoClient(http_client, settings)


# --- 正常系: 送信クエリと本文 ---------------------------------------------------


@pytest.mark.anyio
async def test_fetch_forecast_sends_all_variables_in_one_call(
    client: OpenMeteoClient, http_router: respx.MockRouter
) -> None:
    body = '{"hourly": {"time": []}}'
    route = http_router.get(FORECAST_URL).mock(return_value=httpx.Response(200, text=body))

    result = await client.fetch_forecast(LAT, LON, START, END)

    assert result == body
    assert route.call_count == 1
    params = dict(route.calls.last.request.url.params)
    assert params == {
        "latitude": "35.62",
        "longitude": "139.78",
        "hourly": FORECAST_HOURLY,
        "wind_speed_unit": "ms",
        "timezone": "Asia/Tokyo",
        "start_date": "2026-12-10",
        "end_date": "2026-12-13",
    }


@pytest.mark.anyio
async def test_fetch_marine_sends_all_variables_in_one_call(
    client: OpenMeteoClient, http_router: respx.MockRouter
) -> None:
    body = '{"latitude": 35.625, "hourly": {"time": []}}'
    route = http_router.get(MARINE_URL).mock(return_value=httpx.Response(200, text=body))

    result = await client.fetch_marine(LAT, LON, START, END)

    assert result == body
    assert route.call_count == 1
    params = dict(route.calls.last.request.url.params)
    assert params == {
        "latitude": "35.62",
        "longitude": "139.78",
        "hourly": MARINE_HOURLY,
        "timezone": "Asia/Tokyo",
        "start_date": "2026-12-10",
        "end_date": "2026-12-13",
    }


@pytest.mark.anyio
@pytest.mark.parametrize(("url", "fetch"), ENDPOINTS)
async def test_request_has_user_agent_and_configured_timeout(
    client: OpenMeteoClient, http_router: respx.MockRouter, url: str, fetch: FetchCall
) -> None:
    route = http_router.get(url).mock(return_value=httpx.Response(200, text="{}"))

    await fetch(client)

    request = route.calls.last.request
    assert request.headers["User-Agent"] == "LetsFishing-test/1.0"
    assert request.extensions["timeout"] == {
        "connect": 7.5,
        "read": 7.5,
        "write": 7.5,
        "pool": 7.5,
    }


@pytest.mark.anyio
async def test_base_urls_come_from_settings(
    http_client: httpx.AsyncClient, http_router: respx.MockRouter
) -> None:
    settings = ConditionsSettings(
        forecast_base_url="https://forecast.example.test/v1/forecast",
        marine_base_url="https://marine.example.test/v1/marine",
    )
    client = OpenMeteoClient(http_client, settings)
    forecast = http_router.get("https://forecast.example.test/v1/forecast").mock(
        return_value=httpx.Response(200, text="F")
    )
    marine = http_router.get("https://marine.example.test/v1/marine").mock(
        return_value=httpx.Response(200, text="M")
    )

    assert await client.fetch_forecast(LAT, LON, START, END) == "F"
    assert await client.fetch_marine(LAT, LON, START, END) == "M"
    assert forecast.call_count == 1
    assert marine.call_count == 1


# --- 異常系: 取得失敗の種別とリトライなし ------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(("url", "fetch"), ENDPOINTS)
async def test_429_is_rate_limited_without_retry(
    client: OpenMeteoClient, http_router: respx.MockRouter, url: str, fetch: FetchCall
) -> None:
    route = http_router.get(url).mock(return_value=httpx.Response(429, text="Too many"))

    with pytest.raises(SourceFetchError) as exc_info:
        await fetch(client)

    assert exc_info.value.kind == "rate_limited"
    assert exc_info.value.status_code == 429
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(("url", "fetch"), ENDPOINTS)
@pytest.mark.parametrize("status", [500, 400, 503, 204])
async def test_other_non_200_is_http_status_without_retry(
    client: OpenMeteoClient,
    http_router: respx.MockRouter,
    url: str,
    fetch: FetchCall,
    status: int,
) -> None:
    route = http_router.get(url).mock(return_value=httpx.Response(status))

    with pytest.raises(SourceFetchError) as exc_info:
        await fetch(client)

    assert exc_info.value.kind == "http_status"
    assert exc_info.value.status_code == status
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(("url", "fetch"), ENDPOINTS)
@pytest.mark.parametrize(
    "exc", [httpx.ReadTimeout("read timed out"), httpx.ConnectTimeout("connect timed out")]
)
async def test_timeout_is_timeout_without_retry(
    client: OpenMeteoClient,
    http_router: respx.MockRouter,
    url: str,
    fetch: FetchCall,
    exc: httpx.TimeoutException,
) -> None:
    route = http_router.get(url).mock(side_effect=exc)

    with pytest.raises(SourceFetchError) as exc_info:
        await fetch(client)

    assert exc_info.value.kind == "timeout"
    assert exc_info.value.status_code is None
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(("url", "fetch"), ENDPOINTS)
@pytest.mark.parametrize(
    "exc", [httpx.ConnectError("connection refused"), httpx.RemoteProtocolError("bad")]
)
async def test_transport_error_is_network_without_retry(
    client: OpenMeteoClient,
    http_router: respx.MockRouter,
    url: str,
    fetch: FetchCall,
    exc: httpx.TransportError,
) -> None:
    route = http_router.get(url).mock(side_effect=exc)

    with pytest.raises(SourceFetchError) as exc_info:
        await fetch(client)

    assert exc_info.value.kind == "network"
    assert exc_info.value.status_code is None
    assert route.call_count == 1


# === JmaTideTableClient（タスク 3.2） ============================================

JMA_BASE_URL = "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt"
JMA_TK_2026_URL = f"{JMA_BASE_URL}/2026/TK.txt"

# 潮位表テキスト風の 1 行。クライアントはパースせず本文をそのまま返すので、形式の正しさは問わない
JMA_LINE = (
    "  3  6 12 23 38 56 74 91104112115112104 92 78 66 56 50 49 53 63 76 90103"
    "26 1 1TK 444125 1543107999999999999 9 2  0 2140 49999999999999"
)


@pytest.fixture
def jma_client(http_client: httpx.AsyncClient, settings: ConditionsSettings) -> JmaTideTableClient:
    return JmaTideTableClient(http_client, settings)


@pytest.mark.anyio
async def test_jma_fetch_year_returns_body_on_200(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    body = JMA_LINE + "\n" + JMA_LINE + "\n"
    route = http_router.get(JMA_TK_2026_URL).mock(
        return_value=httpx.Response(200, content=body.encode("ascii"))
    )

    result = await jma_client.fetch_year("TK", 2026)

    assert result == body
    assert route.call_count == 1


@pytest.mark.anyio
async def test_jma_url_is_built_from_year_and_station_code(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    route = http_router.get(f"{JMA_BASE_URL}/2027/Z1.txt").mock(
        return_value=httpx.Response(200, content=b"x")
    )

    assert await jma_client.fetch_year("Z1", 2027) == "x"
    assert route.call_count == 1
    assert route.calls.last.request.url.params == httpx.QueryParams()


@pytest.mark.anyio
async def test_jma_base_url_comes_from_settings(
    http_client: httpx.AsyncClient, http_router: respx.MockRouter
) -> None:
    settings = ConditionsSettings(jma_tide_base_url="https://jma.example.test/tide/txt")
    client = JmaTideTableClient(http_client, settings)
    route = http_router.get("https://jma.example.test/tide/txt/2026/TK.txt").mock(
        return_value=httpx.Response(200, content=b"J")
    )

    assert await client.fetch_year("TK", 2026) == "J"
    assert route.call_count == 1


@pytest.mark.anyio
async def test_jma_request_has_user_agent_and_configured_timeout(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(return_value=httpx.Response(200, content=b""))

    await jma_client.fetch_year("TK", 2026)

    request = route.calls.last.request
    assert request.headers["User-Agent"] == "LetsFishing-test/1.0"
    assert request.extensions["timeout"] == {
        "connect": 7.5,
        "read": 7.5,
        "write": 7.5,
        "pool": 7.5,
    }


@pytest.mark.anyio
async def test_jma_body_is_decoded_as_ascii_with_replacement(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    # Content-Type に別の charset が書かれていても ASCII として復号し、不正バイトは置換する
    http_router.get(JMA_TK_2026_URL).mock(
        return_value=httpx.Response(
            200,
            content=b"AB\xff\x80CD",
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )
    )

    result = await jma_client.fetch_year("TK", 2026)

    assert result == "AB\ufffd\ufffdCD"


@pytest.mark.anyio
async def test_jma_404_returns_none_without_retry(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(
        return_value=httpx.Response(404, text="Not Found")
    )

    result = await jma_client.fetch_year("TK", 2026)

    assert result is None
    assert route.call_count == 1


@pytest.mark.anyio
async def test_jma_429_is_rate_limited_without_retry(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(return_value=httpx.Response(429))

    with pytest.raises(SourceFetchError) as exc_info:
        await jma_client.fetch_year("TK", 2026)

    assert exc_info.value.kind == "rate_limited"
    assert exc_info.value.status_code == 429
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize("status", [500, 400, 403, 503, 204])
async def test_jma_other_non_200_is_http_status_without_retry(
    jma_client: JmaTideTableClient, http_router: respx.MockRouter, status: int
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(return_value=httpx.Response(status))

    with pytest.raises(SourceFetchError) as exc_info:
        await jma_client.fetch_year("TK", 2026)

    assert exc_info.value.kind == "http_status"
    assert exc_info.value.status_code == status
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "exc", [httpx.ReadTimeout("read timed out"), httpx.ConnectTimeout("connect timed out")]
)
async def test_jma_timeout_is_timeout_without_retry(
    jma_client: JmaTideTableClient,
    http_router: respx.MockRouter,
    exc: httpx.TimeoutException,
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(side_effect=exc)

    with pytest.raises(SourceFetchError) as exc_info:
        await jma_client.fetch_year("TK", 2026)

    assert exc_info.value.kind == "timeout"
    assert exc_info.value.status_code is None
    assert route.call_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "exc", [httpx.ConnectError("connection refused"), httpx.RemoteProtocolError("bad")]
)
async def test_jma_transport_error_is_network_without_retry(
    jma_client: JmaTideTableClient,
    http_router: respx.MockRouter,
    exc: httpx.TransportError,
) -> None:
    route = http_router.get(JMA_TK_2026_URL).mock(side_effect=exc)

    with pytest.raises(SourceFetchError) as exc_info:
        await jma_client.fetch_year("TK", 2026)

    assert exc_info.value.kind == "network"
    assert exc_info.value.status_code is None
    assert route.call_count == 1
