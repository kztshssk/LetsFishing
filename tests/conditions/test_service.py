"""公開サービス ConditionsService のテスト（タスク 4.2: 入力検証と予報ロード）。

- 入力検証（要件 1.3, 1.4, 1.5, 1.6, 1.7）: 期間順序・期間範囲（今日〜3 日後、Asia/Tokyo）・
  日本周辺範囲・地点コード形式を外部呼び出しとキャッシュ参照の前に検証し、
  ``ConditionsQueryError`` の該当コードを送出する（外部呼び出し 0 回）
- 予報ロード（要件 2.2, 7.1, 7.3, 7.6, 8.2, 8.3, 8.5）: 丸め座標と「今日〜3 日後」の取得窓で扱い、
  新鮮な保存があれば外部を呼ばず、なければ取得してパース成功時だけ保存し、失敗時は許容期間内の
  保存を古いデータとして使い、それもなければ欠損にする。失敗は例外にせず ``SourceLoad`` に変換する

respx（HTTP モック）＋一時ファイル SQLite（``conditions_session_factory``）＋
固定時計（``fixed_clock``、2026-12-09 09:00 JST）で検証する。
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy.orm import Session, sessionmaker

from app.conditions.cache import ConditionsCache, ForecastCacheEntry, coord_key
from app.conditions.clients.jma_tide import JmaTideTableClient
from app.conditions.clients.open_meteo import OpenMeteoClient
from app.conditions.models import ConditionsQuery, ConditionsQueryError, SourceKind
from app.conditions.service import ConditionsService
from app.conditions.settings import ConditionsSettings
from app.conditions.stations import TideStationRegistry

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
JMA_URL_PATTERN = r"https://www\.data\.jma\.go\.jp/.*"

# 固定時計（conftest の FIXED_NOW = 2026-12-09 09:00 JST）での今日と取得窓
TODAY = date(2026, 12, 9)
WINDOW_END = date(2026, 12, 12)

# 丸め前の要求座標（丸め 2 桁で 35.69 / 139.69 になる。35.685 は生の round() だと 35.68 にずれる）
LAT = 35.685
LON = 139.6851
ROUNDED_LAT = 35.69
ROUNDED_LON = 139.69

SETTINGS = ConditionsSettings(
    forecast_ttl_minutes=120,
    max_stale_minutes=720,
    cache_coord_decimals=2,
    user_agent="LetsFishing-test/1.0",
)


@pytest.fixture
def forecast_body(fixtures_dir: Path) -> str:
    return (fixtures_dir / "forecast_sample.json").read_text(encoding="utf-8")


@pytest.fixture
def marine_body(fixtures_dir: Path) -> str:
    return (fixtures_dir / "marine_sample.json").read_text(encoding="utf-8")


@pytest.fixture
def http_client() -> httpx.AsyncClient:
    """httpx の非同期クライアント（通信は respx でモックされるため接続は開かれない）。

    同期テスト（入力検証）からも使えるよう同期フィクスチャにしている。
    """
    return httpx.AsyncClient()


@pytest.fixture
def make_service(
    http_client: httpx.AsyncClient,
    conditions_session_factory: sessionmaker[Session],
    sample_stations_csv: Path,
    fixed_clock: Callable[[], datetime],
) -> Callable[..., ConditionsService]:
    """サービスを作る。呼ぶたびに新しい ConditionsCache（別インスタンス）を使う。"""

    def _make(clock: Callable[[], datetime] = fixed_clock) -> ConditionsService:
        return ConditionsService(
            settings=SETTINGS,
            cache=ConditionsCache(conditions_session_factory),
            open_meteo=OpenMeteoClient(http_client, SETTINGS),
            jma=JmaTideTableClient(http_client, SETTINGS),
            stations=TideStationRegistry.from_csv(
                sample_stations_csv, SETTINGS.station_max_distance_km
            ),
            clock=clock,
        )

    return _make


@pytest.fixture
def cache(conditions_session_factory: sessionmaker[Session]) -> ConditionsCache:
    return ConditionsCache(conditions_session_factory)


def _query(start: date = TODAY, end: date = WINDOW_END) -> ConditionsQuery:
    return ConditionsQuery(lat=LAT, lon=LON, start_date=start, end_date=end, tide_station_code=None)


def _entry(
    source: SourceKind,
    body: str,
    fetched_at: datetime,
    window_start: date = TODAY,
    window_end: date = WINDOW_END,
) -> ForecastCacheEntry:
    return ForecastCacheEntry(
        source=source,
        lat_key_e=coord_key(LAT, 2),
        lon_key_e=coord_key(LON, 2),
        window_start=window_start,
        window_end=window_end,
        fetched_at=fetched_at,
        body=body,
    )


# ---------------------------------------------------------------------------
# 入力検証
# ---------------------------------------------------------------------------

INVALID_QUERIES = [
    pytest.param(
        {"start_date": date(2026, 12, 11), "end_date": date(2026, 12, 10)},
        "invalid_date_order",
        id="start-after-end",
    ),
    pytest.param(
        {"start_date": date(2026, 12, 8), "end_date": date(2026, 12, 9)},
        "date_out_of_range",
        id="yesterday",
    ),
    pytest.param(
        {"start_date": date(2026, 12, 10), "end_date": date(2026, 12, 13)},
        "date_out_of_range",
        id="four-days-ahead",
    ),
    pytest.param({"lat": 19.99}, "coordinate_out_of_range", id="lat-below"),
    pytest.param({"lat": 46.01}, "coordinate_out_of_range", id="lat-above"),
    pytest.param({"lon": 121.99}, "coordinate_out_of_range", id="lon-below"),
    pytest.param({"lon": 154.01}, "coordinate_out_of_range", id="lon-above"),
    pytest.param({"tide_station_code": "tk"}, "invalid_station_code", id="lowercase"),
    pytest.param({"tide_station_code": "T"}, "invalid_station_code", id="one-char"),
    pytest.param({"tide_station_code": "TK1"}, "invalid_station_code", id="three-chars"),
    pytest.param({"tide_station_code": ""}, "invalid_station_code", id="empty"),
    pytest.param({"tide_station_code": "T-"}, "invalid_station_code", id="symbol"),
]


@pytest.mark.parametrize(("overrides", "code"), INVALID_QUERIES)
def test_validate_query_rejects_invalid_input_with_code(
    make_service: Callable[..., ConditionsService], overrides: dict[str, object], code: str
) -> None:
    kwargs: dict[str, object] = {
        "lat": LAT,
        "lon": LON,
        "start_date": TODAY,
        "end_date": WINDOW_END,
        "tide_station_code": None,
    }
    kwargs.update(overrides)
    with pytest.raises(ConditionsQueryError) as exc_info:
        make_service().validate_query(**kwargs)  # type: ignore[arg-type]
    assert exc_info.value.code == code
    assert str(exc_info.value)


@pytest.mark.anyio
@pytest.mark.parametrize(("overrides", "code"), INVALID_QUERIES)
async def test_invalid_input_makes_no_external_calls(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    overrides: dict[str, object],
    code: str,
) -> None:
    """入力エラーは外部呼び出しの前に送出され、HTTP 呼び出しは 0 回。"""
    forecast = http_router.get(FORECAST_URL).respond(200, text="{}")
    marine = http_router.get(MARINE_URL).respond(200, text="{}")
    jma = http_router.get(url__regex=JMA_URL_PATTERN).respond(404)
    kwargs: dict[str, object] = {
        "lat": LAT,
        "lon": LON,
        "start_date": TODAY,
        "end_date": WINDOW_END,
        "tide_station_code": None,
    }
    kwargs.update(overrides)
    service = make_service()
    with pytest.raises(ConditionsQueryError) as exc_info:
        query = service.validate_query(**kwargs)  # type: ignore[arg-type]
        await service.load_forecasts(query)
    assert exc_info.value.code == code
    assert forecast.call_count == 0
    assert marine.call_count == 0
    assert jma.call_count == 0


def test_invalid_date_order_is_checked_before_range(
    make_service: Callable[..., ConditionsService],
) -> None:
    """開始日 > 終了日で、かつ範囲外でも、期間順序の誤りとして報告する。"""
    with pytest.raises(ConditionsQueryError) as exc_info:
        make_service().validate_query(
            lat=LAT,
            lon=LON,
            start_date=date(2026, 12, 20),
            end_date=date(2026, 12, 1),
            tide_station_code=None,
        )
    assert exc_info.value.code == "invalid_date_order"


@pytest.mark.parametrize(
    ("lat", "lon", "start", "end", "code"),
    [
        pytest.param(LAT, LON, TODAY, TODAY, None, id="today-only"),
        pytest.param(LAT, LON, WINDOW_END, WINDOW_END, None, id="three-days-ahead"),
        pytest.param(20.0, 122.0, TODAY, WINDOW_END, "TK", id="lower-bounds-with-code"),
        pytest.param(46.0, 154.0, TODAY, WINDOW_END, "Z9", id="upper-bounds-with-code"),
    ],
)
def test_validate_query_accepts_valid_input_and_echoes_query(
    make_service: Callable[..., ConditionsService],
    lat: float,
    lon: float,
    start: date,
    end: date,
    code: str | None,
) -> None:
    query = make_service().validate_query(
        lat=lat, lon=lon, start_date=start, end_date=end, tide_station_code=code
    )
    assert query == ConditionsQuery(
        lat=lat, lon=lon, start_date=start, end_date=end, tide_station_code=code
    )


def test_today_is_the_asia_tokyo_date_of_the_clock(
    make_service: Callable[..., ConditionsService],
) -> None:
    """UTC では前日でも、Asia/Tokyo の暦日で今日を判定する。

    2026-12-08T23:30Z は 2026-12-09 08:30 JST。
    """
    from datetime import UTC

    service = make_service(clock=lambda: datetime(2026, 12, 8, 23, 30, tzinfo=UTC))
    query = service.validate_query(
        lat=LAT, lon=LON, start_date=TODAY, end_date=WINDOW_END, tide_station_code=None
    )
    assert query.start_date == TODAY
    with pytest.raises(ConditionsQueryError) as exc_info:
        service.validate_query(
            lat=LAT,
            lon=LON,
            start_date=date(2026, 12, 8),
            end_date=TODAY,
            tide_station_code=None,
        )
    assert exc_info.value.code == "date_out_of_range"


def test_default_clock_is_now_jst() -> None:
    import inspect

    from app.core.time import now_jst

    signature = inspect.signature(ConditionsService.__init__)
    assert signature.parameters["clock"].default is now_jst


# ---------------------------------------------------------------------------
# 予報ロード（キャッシュ方針）
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_cache_miss_fetches_window_with_rounded_coords_and_stores(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    forecast_route = http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    marine_route = http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, marine = await make_service().load_forecasts(_query(TODAY, date(2026, 12, 10)))

    # 1 ソースにつき 1 回の取得（要件 2.2）。丸め座標・取得窓（今日〜3 日後）で問い合わせる
    assert forecast_route.call_count == 1
    assert marine_route.call_count == 1
    for route in (forecast_route, marine_route):
        params = route.calls.last.request.url.params
        assert float(params["latitude"]) == ROUNDED_LAT
        assert float(params["longitude"]) == ROUNDED_LON
        assert params["start_date"] == "2026-12-09"
        assert params["end_date"] == "2026-12-12"

    assert forecast.value is not None
    assert forecast.value.wind_speed_ms[0] is not None
    assert forecast.fetched_at == fixed_now
    assert forecast.is_stale is False
    assert forecast.message is None
    assert marine.value is not None
    assert marine.fetched_at == fixed_now
    assert marine.is_stale is False

    # 丸め座標キー・取得窓で保存されている（要件 7.1）
    lat_key, lon_key = coord_key(LAT, 2), coord_key(LON, 2)
    assert (lat_key, lon_key) == (3569, 13969)
    for source, body in ((SourceKind.FORECAST, forecast_body), (SourceKind.MARINE, marine_body)):
        stored = cache.get_forecast(source, lat_key, lon_key)
        assert stored is not None
        assert stored.window_start == TODAY
        assert stored.window_end == WINDOW_END
        assert stored.fetched_at == fixed_now
        assert stored.body == body


@pytest.mark.anyio
async def test_second_request_with_fresh_cache_makes_no_external_calls(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """新鮮な保存があれば外部を呼ばない。近接座標（同じ丸めキー）も同一地点とみなす（要件 7.1）。"""
    forecast_route = http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    marine_route = http_router.get(MARINE_URL).respond(200, text=marine_body)

    first = await make_service().load_forecasts(_query())
    later = fixed_now + timedelta(minutes=120)  # TTL ちょうどまでは新鮮
    nearby = ConditionsQuery(
        lat=35.6851,
        lon=139.6899,
        start_date=date(2026, 12, 10),
        end_date=date(2026, 12, 11),
        tide_station_code=None,
    )
    second = await make_service(clock=lambda: later).load_forecasts(nearby)

    assert forecast_route.call_count == 1
    assert marine_route.call_count == 1
    assert second[0].value == first[0].value
    assert second[1].value == first[1].value
    # 保存値の取得時刻（外部から取得した時刻）を示す
    assert second[0].fetched_at == fixed_now
    assert second[0].is_stale is False
    assert second[1].fetched_at == fixed_now
    assert second[1].is_stale is False


@pytest.mark.anyio
async def test_expired_cache_is_refetched_and_overwritten(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """保存期間を過ぎたら取得し直して保存を更新する（要件 7.3）。"""
    old = fixed_now - timedelta(minutes=121)
    cache.put_forecast(_entry(SourceKind.FORECAST, forecast_body, old))
    cache.put_forecast(_entry(SourceKind.MARINE, marine_body, old))
    forecast_route = http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    marine_route = http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, marine = await make_service().load_forecasts(_query())

    assert forecast_route.call_count == 1
    assert marine_route.call_count == 1
    assert forecast.fetched_at == fixed_now
    assert forecast.is_stale is False
    assert marine.fetched_at == fixed_now
    stored = cache.get_forecast(SourceKind.FORECAST, coord_key(LAT, 2), coord_key(LON, 2))
    assert stored is not None
    assert stored.fetched_at == fixed_now


@pytest.mark.anyio
async def test_cache_window_not_covering_request_is_refetched(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """前日の取得窓（12/8〜12/11）は 12/12 を含まないので、新しくても再取得する。"""
    cache.put_forecast(
        _entry(
            SourceKind.FORECAST,
            forecast_body,
            fixed_now - timedelta(minutes=10),
            window_start=date(2026, 12, 8),
            window_end=date(2026, 12, 11),
        )
    )
    forecast_route = http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, _ = await make_service().load_forecasts(_query(TODAY, WINDOW_END))

    assert forecast_route.call_count == 1
    assert forecast.fetched_at == fixed_now


@pytest.mark.anyio
async def test_fetch_failure_uses_stale_usable_cache(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """再取得に失敗し、許容期間内の保存があれば古いデータとして使う（要件 7.6, 8.2）。"""
    stale_at = fixed_now - timedelta(hours=5)
    cache.put_forecast(_entry(SourceKind.FORECAST, forecast_body, stale_at))
    cache.put_forecast(_entry(SourceKind.MARINE, marine_body, stale_at))
    http_router.get(FORECAST_URL).respond(500)
    http_router.get(MARINE_URL).mock(side_effect=httpx.ReadTimeout("timed out"))

    forecast, marine = await make_service().load_forecasts(_query())

    assert forecast.value is not None
    assert forecast.is_stale is True
    assert forecast.fetched_at == stale_at
    assert forecast.message == "http_status (500)"
    assert marine.value is not None
    assert marine.is_stale is True
    assert marine.fetched_at == stale_at
    assert marine.message == "timeout"
    # 失敗した取得は保存しない（保存済みの取得時刻は古いまま）
    stored = cache.get_forecast(SourceKind.FORECAST, coord_key(LAT, 2), coord_key(LON, 2))
    assert stored is not None
    assert stored.fetched_at == stale_at


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        pytest.param(httpx.Response(429), "rate_limited (429)", id="rate-limited"),
        pytest.param(httpx.Response(503), "http_status (503)", id="http-status"),
        pytest.param(httpx.ConnectTimeout("timed out"), "timeout", id="timeout"),
        pytest.param(httpx.ConnectError("refused"), "network", id="network"),
    ],
)
async def test_fetch_failure_without_cache_is_missing_and_does_not_raise(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    marine_body: str,
    fixed_now: datetime,
    response: httpx.Response | Exception,
    message: str,
) -> None:
    """失敗は例外にせず欠損にし、他のソースには波及しない（要件 8.2, 8.3）。"""
    route = http_router.get(FORECAST_URL)
    if isinstance(response, Exception):
        route.mock(side_effect=response)
    else:
        route.mock(return_value=response)
    http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, marine = await make_service().load_forecasts(_query())

    assert route.call_count == 1  # リトライしない
    assert forecast.value is None
    assert forecast.fetched_at is None
    assert forecast.is_stale is False
    assert forecast.message == message
    assert cache.get_forecast(SourceKind.FORECAST, coord_key(LAT, 2), coord_key(LON, 2)) is None
    # 海洋予報は正常に返る
    assert marine.value is not None
    assert marine.fetched_at == fixed_now
    assert marine.message is None


@pytest.mark.anyio
async def test_fetch_failure_with_too_old_cache_is_missing(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """許容期間（TTL 120 分＋許容 720 分）を過ぎた保存は使わない。"""
    cache.put_forecast(
        _entry(SourceKind.FORECAST, forecast_body, fixed_now - timedelta(minutes=841))
    )
    http_router.get(FORECAST_URL).respond(500)
    http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, _ = await make_service().load_forecasts(_query())

    assert forecast.value is None
    assert forecast.fetched_at is None
    assert forecast.is_stale is False
    assert forecast.message == "http_status (500)"


@pytest.mark.anyio
async def test_fetched_invalid_format_is_not_stored_and_missing(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    fixed_now: datetime,
) -> None:
    """取得できたがパースに失敗した本文は保存せず欠損にする（要件 8.5）。"""
    http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    http_router.get(MARINE_URL).respond(200, text='{"unexpected": true}')

    forecast, marine = await make_service().load_forecasts(_query())

    assert forecast.value is not None
    assert marine.value is None
    assert marine.fetched_at is None
    assert marine.is_stale is False
    assert marine.message == "invalid format"
    assert cache.get_forecast(SourceKind.MARINE, coord_key(LAT, 2), coord_key(LON, 2)) is None


@pytest.mark.anyio
async def test_fetched_invalid_format_falls_back_to_stale_cache(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    stale_at = fixed_now - timedelta(hours=3)
    cache.put_forecast(_entry(SourceKind.MARINE, marine_body, stale_at))
    http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    http_router.get(MARINE_URL).respond(200, text="not json")

    _, marine = await make_service().load_forecasts(_query())

    assert marine.value is not None
    assert marine.is_stale is True
    assert marine.fetched_at == stale_at
    assert marine.message == "invalid format"
    stored = cache.get_forecast(SourceKind.MARINE, coord_key(LAT, 2), coord_key(LON, 2))
    assert stored is not None
    assert stored.body == marine_body


@pytest.mark.anyio
async def test_fresh_cache_with_invalid_body_is_refetched_and_overwritten(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    forecast_body: str,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    """保存済み本文のパースに失敗したら、そのエントリを使わず再取得する。"""
    cache.put_forecast(_entry(SourceKind.FORECAST, "broken", fixed_now - timedelta(minutes=5)))
    forecast_route = http_router.get(FORECAST_URL).respond(200, text=forecast_body)
    http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, _ = await make_service().load_forecasts(_query())

    assert forecast_route.call_count == 1
    assert forecast.value is not None
    assert forecast.fetched_at == fixed_now
    stored = cache.get_forecast(SourceKind.FORECAST, coord_key(LAT, 2), coord_key(LON, 2))
    assert stored is not None
    assert stored.body == forecast_body


@pytest.mark.anyio
async def test_invalid_cached_body_is_not_used_as_stale_fallback(
    make_service: Callable[..., ConditionsService],
    http_router: respx.MockRouter,
    cache: ConditionsCache,
    marine_body: str,
    fixed_now: datetime,
) -> None:
    cache.put_forecast(_entry(SourceKind.FORECAST, "broken", fixed_now - timedelta(hours=3)))
    http_router.get(FORECAST_URL).respond(500)
    http_router.get(MARINE_URL).respond(200, text=marine_body)

    forecast, _ = await make_service().load_forecasts(_query())

    assert forecast.value is None
    assert forecast.is_stale is False
    assert forecast.fetched_at is None
    assert forecast.message == "http_status (500)"
