"""条件データ機能の結合テスト（5.2: HTTP モック＋一時ファイル SQLite＋固定時計）。

実アプリ ``create_app(test_settings, DEFAULT_FEATURES)`` を TestClient で起動し（lifespan で
``init_db`` → spots / conditions の起動フック）、テスト用ルートから
``Depends(get_conditions_service)`` → ``ConditionsService.get_conditions`` を呼ぶ。
本番の起動フック・設定既定値・同梱の観測地点マスタ（全 239 地点）・httpx クライアント・
キャッシュ（一時ファイル SQLite）をそのまま使い、外部 3 取得先（Open-Meteo 気象予報・海洋予報、
気象庁潮位表）だけを respx でモックする。

時計の注入: 起動フックは ``ConditionsService`` を既定の時計（``now_jst``）で組み立てるため、
本番コードを変えずに時計を差し込めるよう、テストでは ``app.conditions.feature`` が参照する
``ConditionsService`` を ``functools.partial(ConditionsService, clock=<可変の固定時計>)`` に
差し替える（起動フック自体は本番のまま実行される）。

フィクスチャの時刻合わせ（導出方法）:
- 気象庁の実データ断片（``jma_tide_sample.txt``）は TK の 2025-12-29〜2026-01-03 なので、
  時計を 2025-12-30 09:00 JST（取得窓 2025-12-30〜2026-01-02）に置き、要求は 12/31〜1/1 とする
- Open-Meteo の応答サンプル（``forecast_sample.json`` / ``marine_sample.json``）は
  2026-12-10 00:00〜05:00 の 6 時間分しかない。そこで取得窓の 96 時間（4 日 × 24 時間）に
  合わせて ``hourly.time`` を窓の初日 00:00 から 1 時間刻みで作り直し、各変数の値は元の 6 個を
  先頭から循環させて並べる（i 時間目の値 = 元の ``i % 6`` 番目。null もそのまま循環する）。
  ``latitude`` / ``longitude`` / 単位 / UTC オフセットなど ``hourly`` 以外は元のまま使う
- これで 1 つのシナリオの中で 3 ソースすべてが要求期間の値を持つ

既知の不足（ユーザー決定、tasks.md 4.1 の注記）: 気象庁の潮位を使うときの TIDE の
``SourceStatus.fetched_at`` は None。失敗扱いにせず、None であることを明示的に検証する。
"""

import functools
import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import httpx
import pytest
import respx
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.conditions.attribution import get_attributions
from app.conditions.dependencies import get_conditions_service
from app.conditions.models import (
    SCHEMA_VERSION,
    ConditionsQueryError,
    MarineConditions,
    SourceKind,
    SourceState,
    SourceStatus,
    StationSelection,
    TideDatum,
    TideFallbackReason,
    TideSource,
)
from app.conditions.service import ConditionsService
from app.conditions.settings import ConditionsSettings
from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.time import JST
from app.main import DEFAULT_FEATURES

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
JMA_BASE = "https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt"
JMA_URL_PATTERN = r"https://www\.data\.jma\.go\.jp/.*"

# 時計: 2025-12-30 09:00 JST → 取得窓 2025-12-30〜2026-01-02（4 日）
NOW = datetime(2025, 12, 30, 9, 0, tzinfo=JST)
WINDOW_START = date(2025, 12, 30)
WINDOW_DAYS = 4
# 年をまたぐ要求期間（2025 年と 2026 年の潮位表を読む）
START = date(2025, 12, 31)
END = date(2026, 1, 1)

# 東京湾（同梱マスタの最寄りは TK 東京、約 3.5 km）
LAT = 35.62
LON = 139.78

DEFAULTS = ConditionsSettings()
TTL = timedelta(minutes=DEFAULTS.forecast_ttl_minutes)
MAX_STALE = timedelta(minutes=DEFAULTS.max_stale_minutes)


def _jma_url(year: int, code: str = "TK") -> str:
    return f"{JMA_BASE}/{year}/{code}.txt"


class MutableClock:
    """テストから進められる固定時計（Asia/Tokyo の aware 時刻を返す）。"""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now = self.now + delta


def _shift_open_meteo(body: str, window_start: date, days: int) -> str:
    """6 時間分の応答サンプルを取得窓の全時間に合わせる（値は元の並びを循環させる）。"""
    data = json.loads(body)
    hourly = data["hourly"]
    original_len = len(hourly["time"])
    hours = days * 24
    first = datetime(window_start.year, window_start.month, window_start.day)
    shifted: dict[str, list[object]] = {
        "time": [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(hours)]
    }
    for key, values in hourly.items():
        if key != "time":
            shifted[key] = [values[i % original_len] for i in range(hours)]
    data["hourly"] = shifted
    return json.dumps(data)


@pytest.fixture
def raw_forecast(fixtures_dir: Path) -> dict[str, list[object]]:
    return json.loads((fixtures_dir / "forecast_sample.json").read_text(encoding="utf-8"))["hourly"]


@pytest.fixture
def raw_marine(fixtures_dir: Path) -> dict[str, list[object]]:
    return json.loads((fixtures_dir / "marine_sample.json").read_text(encoding="utf-8"))["hourly"]


@pytest.fixture
def forecast_body(fixtures_dir: Path) -> str:
    raw = (fixtures_dir / "forecast_sample.json").read_text(encoding="utf-8")
    return _shift_open_meteo(raw, WINDOW_START, WINDOW_DAYS)


@pytest.fixture
def marine_body(fixtures_dir: Path) -> str:
    raw = (fixtures_dir / "marine_sample.json").read_text(encoding="utf-8")
    return _shift_open_meteo(raw, WINDOW_START, WINDOW_DAYS)


@pytest.fixture
def jma_bodies(fixtures_dir: Path) -> dict[int, str]:
    """実データ断片を年ごとのファイル本文に分ける（YYMMDD の YY で判定）。"""
    lines = (fixtures_dir / "jma_tide_sample.txt").read_text(encoding="ascii").splitlines()
    by_year: dict[int, list[str]] = {}
    for line in lines:
        if line.strip():
            by_year.setdefault(2000 + int(line[72:74]), []).append(line)
    return {year: "\n".join(rows) + "\n" for year, rows in by_year.items()}


@pytest.fixture
def clock() -> MutableClock:
    return MutableClock(NOW)


@pytest.fixture(autouse=True)
def _inject_clock(monkeypatch: pytest.MonkeyPatch, clock: MutableClock) -> None:
    """起動フックが組み立てるサービスに可変の固定時計を渡す（本番コードは変えない）。"""
    import app.conditions.feature as feature

    monkeypatch.setattr(
        feature, "ConditionsService", functools.partial(ConditionsService, clock=clock)
    )


def _build_app(test_settings: Settings) -> FastAPI:
    """既定構成の実アプリに、依存でサービスを得て ``get_conditions`` を呼ぶルートを足す。"""
    app = create_app(test_settings, DEFAULT_FEATURES)

    @app.get("/_it/conditions")
    async def conditions_probe(
        service: Annotated[ConditionsService, Depends(get_conditions_service)],
        lat: float,
        lon: float,
        start: date,
        end: date,
        code: str | None = None,
    ) -> object:
        try:
            result = await service.get_conditions(
                lat=lat, lon=lon, start_date=start, end_date=end, tide_station_code=code
            )
        except ConditionsQueryError as exc:
            return JSONResponse(status_code=422, content={"code": exc.code})
        return result.model_dump(mode="json")

    return app


@contextmanager
def _running(test_settings: Settings) -> Iterator[TestClient]:
    """アプリを起動（lifespan 実行）し、終了時にエンジンを破棄する。"""
    app = _build_app(test_settings)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.state.engine.dispose()


@pytest.fixture
def running(test_settings: Settings) -> Callable[[], AbstractContextManager[TestClient]]:
    return lambda: _running(test_settings)


@pytest.fixture
def app_client(test_settings: Settings) -> Iterator[TestClient]:
    with _running(test_settings) as test_client:
        yield test_client


def _get(
    client: TestClient,
    *,
    lat: float = LAT,
    lon: float = LON,
    start: date = START,
    end: date = END,
    code: str | None = None,
) -> MarineConditions:
    params: dict[str, str] = {
        "lat": str(lat),
        "lon": str(lon),
        "start": start.isoformat(),
        "end": end.isoformat(),
    }
    if code is not None:
        params["code"] = code
    response = client.get("/_it/conditions", params=params)
    assert response.status_code == 200, response.text
    return MarineConditions.model_validate(response.json())


def _sources(result: MarineConditions) -> dict[SourceKind, SourceStatus]:
    return {s.source: s for s in result.sources}


class Routes:
    """外部 3 取得先のルート（呼び出し回数の確認用）。"""

    def __init__(
        self,
        router: respx.MockRouter,
        forecast_body: str,
        marine_body: str,
        jma_bodies: dict[int, str],
    ) -> None:
        self.forecast = router.get(FORECAST_URL).respond(200, text=forecast_body)
        self.marine = router.get(MARINE_URL).respond(200, text=marine_body)
        self.jma_2025 = router.get(_jma_url(2025)).respond(200, text=jma_bodies[2025])
        self.jma_2026 = router.get(_jma_url(2026)).respond(200, text=jma_bodies[2026])
        # 上記以外の気象庁 URL（他地点など）は 404
        self.jma_other = router.get(url__regex=JMA_URL_PATTERN).respond(404)

    def counts(self) -> tuple[int, int, int, int, int]:
        return (
            self.forecast.call_count,
            self.marine.call_count,
            self.jma_2025.call_count,
            self.jma_2026.call_count,
            self.jma_other.call_count,
        )


@pytest.fixture
def routes(
    http_router: respx.MockRouter,
    forecast_body: str,
    marine_body: str,
    jma_bodies: dict[int, str],
) -> Routes:
    return Routes(http_router, forecast_body, marine_body, jma_bodies)


# ---------------------------------------------------------------------------
# 正常系（要件 1.1, 2.1, 3.1, 3.2, 3.3, 4.4, 6.5, 8.1, 9.1）
# ---------------------------------------------------------------------------


def test_all_three_sources_ok_full_stack(
    app_client: TestClient,
    routes: Routes,
    raw_forecast: dict[str, list[object]],
    raw_marine: dict[str, list[object]],
) -> None:
    result = _get(app_client)

    # 形・版・要求値のエコー
    assert result.schema_version == SCHEMA_VERSION == "1.0"
    assert result.generated_at == NOW
    assert result.query.start_date == START
    assert result.query.end_date == END
    assert len(result.hourly) == 2 * 24
    assert result.hourly[0].time == datetime(2025, 12, 31, 0, 0, tzinfo=JST)
    assert result.hourly[-1].time == datetime(2026, 1, 1, 23, 0, tzinfo=JST)
    assert [d.date for d in result.daily] == [START, END]

    # 外部呼び出しは各 1 回（潮位表は年ごとに 1 回）
    assert routes.counts() == (1, 1, 1, 1, 0)

    # 全ソース正常。予報は今回取得した時刻、気象庁潮位は既知の不足で fetched_at=None
    statuses = _sources(result)
    assert [s.source for s in result.sources] == [
        SourceKind.FORECAST,
        SourceKind.MARINE,
        SourceKind.TIDE,
    ]
    assert all(s.state is SourceState.OK for s in result.sources)
    assert all(s.is_stale is False for s in result.sources)
    assert statuses[SourceKind.FORECAST].fetched_at == NOW
    assert statuses[SourceKind.MARINE].fetched_at == NOW
    assert statuses[SourceKind.TIDE].fetched_at is None  # 既知の不足（ユーザー決定）

    # 3 ソースの値が時刻で突き合わされている（2025-12-31 00:00 = 窓の 24 時間目 → 元の 0 番目）
    first = result.hourly[0]
    assert first.wind_speed_ms == raw_forecast["wind_speed_10m"][0]
    assert first.wave_height_m == raw_marine["wave_height"][0]
    assert first.tide_cm == 118  # 気象庁 TK 2025-12-31 00 時の実データ
    assert all(h.wind_speed_ms is not None for h in result.hourly)
    assert all(h.wave_height_m is not None for h in result.hourly)
    assert all(h.tide_cm is not None for h in result.hourly)
    # 元データの null（突風の 2 番目）は値なしのまま
    assert raw_forecast["wind_gusts_10m"][2] is None
    assert result.hourly[2].wind_gust_ms is None

    # 潮汐は気象庁（潮位表基準面）、地点は同梱マスタから自動選択した TK
    assert result.tide.source is TideSource.JMA
    assert result.tide.datum is TideDatum.JMA_TIDE_TABLE_DATUM
    assert result.tide.fallback_reason is None
    assert result.tide.station is not None
    assert result.tide.station.code == "TK"
    assert result.tide.station.selection is StationSelection.NEAREST
    for day in result.daily:
        assert day.sunrise is not None
        assert day.sunset is not None
        assert day.tide_phase is not None
        assert day.high_tides
        assert all(not e.estimated for e in day.high_tides + day.low_tides)

    # 海洋予報の格子点（35.625, 139.875 は要求座標から 5 km 以上 → 遠方）
    assert result.marine_grid is not None
    assert result.marine_grid.lat == pytest.approx(35.625)
    assert result.marine_grid.is_far is True

    # 出典は Open-Meteo と気象庁の両方（共通レイアウトの定義と同じ内容・順序）
    assert result.attributions == get_attributions()
    assert [a.provider for a in result.attributions] == ["open_meteo", "jma"]


# ---------------------------------------------------------------------------
# キャッシュ（要件 2.2, 7.1, 7.3, 7.4, 7.5, 7.6）
# ---------------------------------------------------------------------------


def test_repeat_request_uses_cache_and_ttl_expiry_refetches_forecasts_only(
    running: Callable[[], AbstractContextManager[TestClient]],
    routes: Routes,
    clock: MutableClock,
) -> None:
    with running() as client:
        _get(client)
        assert routes.counts() == (1, 1, 1, 1, 0)

        # 同じ要求の繰り返し → 外部呼び出しなし
        again = _get(client)
        assert routes.counts() == (1, 1, 1, 1, 0)
        assert all(s.state is SourceState.OK for s in again.sources)
        assert _sources(again)[SourceKind.FORECAST].fetched_at == NOW

        # 同じ年の別期間でも、潮位表は地点・年あたり 1 回だけ
        _get(client, start=WINDOW_START, end=START)
        assert routes.counts() == (1, 1, 1, 1, 0)

    # 別プロセス相当（同じ SQLite ファイルで新しいアプリ・キャッシュ・サービス）でも再利用する
    with running() as client:
        clock.advance(TTL - timedelta(minutes=1))
        reused = _get(client)
        assert routes.counts() == (1, 1, 1, 1, 0)
        assert _sources(reused)[SourceKind.FORECAST].fetched_at == NOW

        # TTL 経過後 → 気象予報・海洋予報だけ再取得。潮位表（ok の保存）は期限なしで再利用
        clock.advance(timedelta(minutes=2))
        refreshed = _get(client)
        assert routes.counts() == (2, 2, 1, 1, 0)
        assert _sources(refreshed)[SourceKind.FORECAST].fetched_at == clock.now
        assert _sources(refreshed)[SourceKind.MARINE].fetched_at == clock.now
        assert refreshed.tide.source is TideSource.JMA


# ---------------------------------------------------------------------------
# 劣化（要件 6.5, 7.6, 8.1, 8.2, 8.3, 8.4）
# ---------------------------------------------------------------------------


def test_forecast_timeout_leaves_other_sources_intact(
    app_client: TestClient,
    http_router: respx.MockRouter,
    marine_body: str,
    jma_bodies: dict[int, str],
) -> None:
    forecast = http_router.get(FORECAST_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    http_router.get(MARINE_URL).respond(200, text=marine_body)
    http_router.get(_jma_url(2025)).respond(200, text=jma_bodies[2025])
    http_router.get(_jma_url(2026)).respond(200, text=jma_bodies[2026])

    result = _get(app_client)

    assert forecast.call_count == 1  # リトライしない
    statuses = _sources(result)
    assert statuses[SourceKind.FORECAST].state is SourceState.MISSING
    assert statuses[SourceKind.FORECAST].message == "timeout"
    assert statuses[SourceKind.FORECAST].fetched_at is None
    assert statuses[SourceKind.MARINE].state is SourceState.OK
    assert statuses[SourceKind.TIDE].state is SourceState.OK
    assert len(result.hourly) == 48
    assert all(h.wind_speed_ms is None and h.weather_code is None for h in result.hourly)
    assert all(h.wave_height_m is not None for h in result.hourly)
    assert all(h.tide_cm is not None for h in result.hourly)
    assert result.tide.source is TideSource.JMA
    # 気象予報は使っていないが、Open-Meteo（海洋予報）と気象庁は使っている
    assert [a.provider for a in result.attributions] == ["open_meteo", "jma"]


def test_stale_cache_within_tolerance_is_shown_as_stale_then_missing_beyond(
    app_client: TestClient,
    routes: Routes,
    clock: MutableClock,
    raw_forecast: dict[str, list[object]],
) -> None:
    _get(app_client)
    assert routes.counts() == (1, 1, 1, 1, 0)

    # TTL 切れ・許容期間内で、気象予報の再取得が失敗 → 保存値を古いデータとして使う
    routes.forecast.mock(return_value=httpx.Response(503))
    clock.advance(timedelta(hours=3))
    stale = _get(app_client)

    assert routes.forecast.call_count == 2
    forecast_status = _sources(stale)[SourceKind.FORECAST]
    assert forecast_status.state is SourceState.OK
    assert forecast_status.is_stale is True
    assert forecast_status.fetched_at == NOW  # 元の取得時刻を示す
    assert stale.hourly[0].wind_speed_ms == raw_forecast["wind_speed_10m"][0]
    # 海洋予報は再取得に成功して新鮮
    marine_status = _sources(stale)[SourceKind.MARINE]
    assert marine_status.is_stale is False
    assert marine_status.fetched_at == clock.now

    # 許容古さを超えると、保存値も使えず欠損
    clock.now = NOW + TTL + MAX_STALE + timedelta(minutes=1)
    assert clock.now.date() == NOW.date()  # 取得窓は同じまま（窓非包含ではなく古さで外れる）
    too_old = _get(app_client)
    assert _sources(too_old)[SourceKind.FORECAST].state is SourceState.MISSING
    assert _sources(too_old)[SourceKind.FORECAST].is_stale is False
    assert all(h.wind_speed_ms is None for h in too_old.hourly)


def test_all_sources_failing_still_returns_computed_values(
    app_client: TestClient, http_router: respx.MockRouter
) -> None:
    http_router.get(FORECAST_URL).respond(500)
    http_router.get(MARINE_URL).mock(side_effect=httpx.ConnectError("down"))
    http_router.get(url__regex=JMA_URL_PATTERN).mock(side_effect=httpx.ConnectTimeout("slow"))

    result = _get(app_client)

    assert all(s.state is SourceState.MISSING for s in result.sources)
    assert result.tide.source is None
    assert result.tide.fallback_reason is TideFallbackReason.FETCH_FAILED
    assert result.marine_grid is None
    assert len(result.hourly) == 48
    assert all(h.wind_speed_ms is None and h.tide_cm is None for h in result.hourly)
    # 算出値（日の出入り・月齢・潮回り）は外部ソースの成否に関係なく入る
    for day in result.daily:
        assert day.sunrise is not None
        assert day.sunset is not None
        assert day.moon_age_days is not None
        assert day.tide_phase is not None
        assert day.high_tides == []
        assert day.low_tides == []
    # 使ったソースがないので出典もない
    assert result.attributions == []


# ---------------------------------------------------------------------------
# 年またぎ（要件 4.4, 5.1, 5.2, 5.3, 7.4, 7.5）
# ---------------------------------------------------------------------------


def test_year_boundary_with_next_year_not_published_falls_back_for_whole_period(
    app_client: TestClient,
    routes: Routes,
    clock: MutableClock,
    raw_marine: dict[str, list[object]],
) -> None:
    routes.jma_2026.respond(404)

    result = _get(app_client)

    # 2 年分を取得し、翌年が 404 → 期間全体が海洋予報の海面高度（平均海面）
    assert routes.counts() == (1, 1, 1, 1, 0)
    assert result.tide.source is TideSource.OPEN_METEO
    assert result.tide.datum is TideDatum.MSL
    assert result.tide.datum_label_ja == "平均海面"
    assert result.tide.fallback_reason is TideFallbackReason.STATION_NOT_PUBLISHED
    assert result.tide.station is not None
    assert result.tide.station.code == "TK"
    tide_status = _sources(result)[SourceKind.TIDE]
    assert tide_status.state is SourceState.FALLBACK
    # フォールバック潮位は海洋予報の取得時刻を引き継ぐ
    assert tide_status.fetched_at == NOW
    # 気象庁の値（2025-12-31 00 時 118 cm）と混在せず、全時刻が海面高度（m → cm）
    sea_level = raw_marine["sea_level_height_msl"]
    for i, row in enumerate(result.hourly):
        expected = sea_level[(24 + i) % len(sea_level)]
        if expected is None:
            assert row.tide_cm is None  # 元データの null（4 番目）は値なしのまま
        else:
            assert isinstance(expected, float)
            assert row.tide_cm == pytest.approx(round(expected * 100, 1))
    assert any(row.tide_cm is None for row in result.hourly)
    # 満干は推定値
    extremes = [e for d in result.daily for e in d.high_tides + d.low_tides]
    assert extremes
    assert all(e.estimated for e in extremes)

    # 404 の記録期間中（24 時間未満）は翌年分を再要求しない
    clock.advance(timedelta(hours=23))
    again = _get(app_client)
    assert routes.jma_2026.call_count == 1
    assert routes.jma_2025.call_count == 1
    assert again.tide.fallback_reason is TideFallbackReason.STATION_NOT_PUBLISHED


# ---------------------------------------------------------------------------
# 地点（要件 4.1, 4.2, 4.3）— 同梱の観測地点マスタ（全 239 地点）を使う
# ---------------------------------------------------------------------------


def test_override_station_code_is_used_over_nearest(app_client: TestClient, routes: Routes) -> None:
    # 大阪湾の座標（最寄りは OS）でも、上書き指定 TK の潮位表を使う
    result = _get(app_client, lat=34.65, lon=135.43, code="TK")

    assert routes.counts() == (1, 1, 1, 1, 0)  # OS の潮位表は要求しない
    assert result.tide.source is TideSource.JMA
    assert result.tide.station is not None
    assert result.tide.station.code == "TK"
    assert result.tide.station.selection is StationSelection.OVERRIDE
    assert result.query.tide_station_code == "TK"


def test_nearest_station_is_selected_automatically(
    app_client: TestClient, http_router: respx.MockRouter, routes: Routes
) -> None:
    # 大阪湾の座標 → 同梱マスタの最寄り OS を自動選択（潮位表は 404 として代替潮位になる）
    result = _get(app_client, lat=34.65, lon=135.43)

    assert result.tide.station is not None
    assert result.tide.station.code == "OS"
    assert result.tide.station.selection is StationSelection.NEAREST
    assert result.tide.station.distance_km is not None
    assert result.tide.station.distance_km < 1.0
    os_calls = [c for c in http_router.calls if c.request.url.path.endswith("/OS.txt")]
    assert len(os_calls) == 2  # 2025 年・2026 年
    assert routes.jma_2025.call_count == 0
    assert result.tide.fallback_reason is TideFallbackReason.STATION_NOT_PUBLISHED


def test_no_station_within_max_distance_falls_back_without_calling_jma(
    app_client: TestClient, routes: Routes
) -> None:
    # 伊豆諸島の南の海上（日本周辺範囲内だが、どの地点からも 50 km 超）
    result = _get(app_client, lat=31.0, lon=140.5)

    assert routes.counts()[2:] == (0, 0, 0)
    assert result.tide.station is None
    assert result.tide.fallback_reason is TideFallbackReason.NO_STATION_IN_RANGE
    assert result.tide.source is TideSource.OPEN_METEO
    assert result.tide.datum is TideDatum.MSL
    assert _sources(result)[SourceKind.TIDE].state is SourceState.FALLBACK


# ---------------------------------------------------------------------------
# 入力検証（要件 1.3〜1.6。外部呼び出し 0 回）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "code"),
    [
        pytest.param({"start": "2025-12-29", "end": "2025-12-30"}, "date_out_of_range", id="past"),
        pytest.param({"start": "2026-01-02", "end": "2026-01-03"}, "date_out_of_range", id="4d"),
        pytest.param({"start": "2026-01-01", "end": "2025-12-31"}, "invalid_date_order", id="ord"),
        pytest.param({"lat": "50.0"}, "coordinate_out_of_range", id="coord"),
        pytest.param({"code": "tk"}, "invalid_station_code", id="code"),
    ],
)
def test_invalid_input_is_rejected_without_external_calls(
    app_client: TestClient, routes: Routes, params: dict[str, str], code: str
) -> None:
    query = {"lat": str(LAT), "lon": str(LON), "start": START.isoformat(), "end": END.isoformat()}
    query.update(params)

    response = app_client.get("/_it/conditions", params=query)

    assert response.status_code == 422
    assert response.json() == {"code": code}
    assert routes.counts() == (0, 0, 0, 0, 0)
