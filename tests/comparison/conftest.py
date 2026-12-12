"""比較機能（spot-comparison）のテスト共通部品。

- 非同期テストは anyio の pytest プラグイン（``@pytest.mark.anyio``）で書き、バックエンドは
  asyncio に固定する
- 時計は ``fixed_clock``（``app.core.time.JST`` の固定時刻を返す。``set_now`` で進められる）。
  フェイクの条件データサービスの「今日」と比較側の時計（``get_clock`` の差し替え）は、
  同じ ``fixed_clock`` を使う。実際の ``ConditionsService`` を使うテストでは、その ``clock`` にも
  同じ ``fixed_clock`` を渡す
- 上流の DTO（``SpotDTO`` / ``MarineConditions``）は ``make_spot`` / ``make_conditions`` で、
  値を差し替えて組み立てる。どちらも上流の Pydantic 検証を通る値を返す
- 条件データサービスは ``fake_conditions``（``FakeConditionsProvider``）に差し替える。
  呼び出し回数・引数・同時実行数の最大値を記録する
- HTTP テストの DB はルートの ``conftest.py`` の一時ファイル SQLite（``test_settings``）を使う
- HTTP テストは ``comparison_client``（釣り場機能＋比較機能で組み立てたアプリの TestClient）を
  使う。``get_clock`` / ``get_comparison_config`` / ``get_conditions_service`` は
  ``fixed_clock`` / ``comparison_config`` / ``fake_conditions`` に差し替え済み。起動フックは
  同梱の既定設定を読む（環境変数を外し、設定のキャッシュを前後で消す）
- 外部 HTTP は ``block_network``（全テストで自動的に有効）で遮断する。比較機能は上流を
  フェイクに差し替えるため外部に出ないはずだが、既定の機能一覧でアプリを起動するテスト
  （条件データ機能の HTTP クライアントを含む）でも実ネットワークに出ないことを保証する

``--import-mode=importlib`` のためテストファイルは本モジュールをインポートできない。
部品はすべてフィクスチャとして渡す（クラスの型注釈が必要な場合は ``Any`` を使う）。
"""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

import anyio
import anyio.lowlevel
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.comparison.config import (
    CONFIG_PATH_ENV,
    DEFAULT_CONFIG_PATH,
    ComparisonConfig,
    get_comparison_config,
    load_comparison_config,
)
from app.comparison.feature import COMPARISON_FEATURE
from app.comparison.router import get_clock
from app.conditions.dependencies import get_conditions_service
from app.conditions.models import (
    SCHEMA_VERSION,
    Attribution,
    ConditionsQuery,
    ConditionsQueryError,
    DailyConditions,
    HourlyConditions,
    MarineConditions,
    MarineGridPoint,
    SourceKind,
    SourceState,
    SourceStatus,
    StationSelection,
    TideDatum,
    TideExtreme,
    TideFallbackReason,
    TideInfo,
    TidePhase,
    TideSource,
    TideStationRef,
)
from app.core.app_factory import create_app
from app.core.config import Settings
from app.core.layout import REQUIRED_ATTRIBUTIONS
from app.core.time import JST
from app.spots.feature import SPOTS_FEATURE
from app.spots.models import SpotDTO, SpotType

# 固定時計の既定時刻（Asia/Tokyo）
FIXED_NOW = datetime(2026, 12, 9, 9, 0, tzinfo=JST)

# 条件データの受け付け期間: 今日〜今日から 3 日後（marine-conditions と同じ規則）
MAX_DAYS_AHEAD = 3
WINDOW_DAYS = MAX_DAYS_AHEAD + 1

# 遠方格子点のしきい値（marine-conditions の既定と同じ値）
FAR_THRESHOLD_KM = 5.0

TideKind = Literal["jma", "fallback", "none"]


# --- 固定時計 -------------------------------------------------------------------


class FixedClock:
    """呼ぶと固定時刻を返す時計。``set`` で時刻を差し替えられる（午前 0 時またぎの再現用）。"""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def set(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise ValueError("FixedClock requires an aware datetime")
        self.now = now

    def today(self) -> date:
        return self.now.astimezone(JST).date()


@pytest.fixture
def anyio_backend() -> str:
    """anyio の pytest プラグインが使うバックエンド（asyncio に固定。trio は使わない）。"""
    return "asyncio"


@pytest.fixture
def fixed_now() -> datetime:
    """固定時計の初期時刻（Asia/Tokyo の aware datetime）。"""
    return FIXED_NOW


@pytest.fixture
def fixed_clock(fixed_now: datetime) -> FixedClock:
    """比較側・フェイクの条件データ側で共有する固定時計。"""
    return FixedClock(fixed_now)


@pytest.fixture
def set_now(fixed_clock: FixedClock) -> Callable[[datetime], None]:
    """共有の固定時計の時刻を差し替える関数。"""
    return fixed_clock.set


@pytest.fixture
def today(fixed_now: datetime) -> date:
    """固定時計の初期時刻の Asia/Tokyo の暦日。"""
    return fixed_now.astimezone(JST).date()


# --- 釣り場ファクトリ -----------------------------------------------------------


@pytest.fixture
def make_spot() -> Callable[..., SpotDTO]:
    """``SpotDTO`` を組み立てる関数。呼ぶたびに ID と座標が変わる（キーワード引数で上書き）。"""
    counter = 0

    def _make(**overrides: Any) -> SpotDTO:
        nonlocal counter
        counter += 1
        values: dict[str, Any] = {
            "id": counter,
            "name": f"釣り場{counter:02d}",
            "lat": round(35.0 + counter * 0.01, 4),
            "lon": round(139.6 + counter * 0.01, 4),
            "spot_type": SpotType.BREAKWATER,
            "sea_bearing_deg": 180,
            "memo": None,
            "is_comparison_target": True,
            "tide_station_override": None,
        }
        values.update(overrides)
        return SpotDTO(**values)

    return _make


# --- 条件データファクトリ -------------------------------------------------------


def _attribution(key: Literal["open_meteo", "jma"]) -> Attribution:
    """出典を core の ``REQUIRED_ATTRIBUTIONS`` から組み立てる（上流と同じ正本を使う）。"""
    for entry in REQUIRED_ATTRIBUTIONS:
        if entry.key == key:
            assert entry.url is not None
            return Attribution(
                provider=key, text=entry.text, url=entry.url, license=entry.license_note
            )
    raise LookupError(key)


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=JST)


_DEFAULT_HOURLY: dict[str, Any] = {
    "wind_speed_ms": 3.0,
    "wind_direction_deg": 0.0,
    "wind_gust_ms": 5.0,
    "precipitation_mm": 0.0,
    "weather_code": 1,
    "wave_height_m": 0.6,
    "wave_direction_deg": 180.0,
    "wave_period_s": 6.0,
    "swell_wave_height_m": 0.4,
    "swell_wave_direction_deg": 190.0,
    "swell_wave_period_s": 9.0,
}

_FORECAST_FIELDS = (
    "wind_speed_ms",
    "wind_direction_deg",
    "wind_gust_ms",
    "precipitation_mm",
    "weather_code",
)
_MARINE_FIELDS = (
    "wave_height_m",
    "wave_direction_deg",
    "wave_period_s",
    "swell_wave_height_m",
    "swell_wave_direction_deg",
    "swell_wave_period_s",
)

_TIDE_PHASES = (TidePhase.SPRING, TidePhase.MIDDLE, TidePhase.NEAP, TidePhase.LONG)


def build_conditions(
    *,
    clock: FixedClock,
    start_date: date | None = None,
    days: int = WINDOW_DAYS,
    lat: float = 35.01,
    lon: float = 139.61,
    tide_station_code: str | None = None,
    tide: TideKind = "jma",
    fallback_reason: TideFallbackReason = TideFallbackReason.NO_STATION_IN_RANGE,
    far_grid_km: float | None = None,
    missing: Iterable[SourceKind] = (),
    stale: Iterable[SourceKind] = (),
    hourly: Mapping[str, Any] | None = None,
    hourly_overrides: Mapping[datetime, Mapping[str, Any]] | None = None,
    daily_overrides: Mapping[date, Mapping[str, Any]] | None = None,
) -> MarineConditions:
    """上流の検証を通る ``MarineConditions`` を組み立てる。

    - ``tide``: ``"jma"``（気象庁潮位・潮位表基準面・推定なし）、``"fallback"``（Open-Meteo の
      代替潮位・平均海面・推定印あり・``fallback_reason``）、``"none"``（潮汐データなし）
    - ``far_grid_km``: 指定すると遠方格子点（``is_far=True``、距離はこの値）
    - ``missing``: 欠損にするソース。該当する時間別の値は ``None``（MARINE 欠損で格子点なし、
      TIDE 欠損は ``tide="none"`` と同じ）
    - ``stale``: TTL 切れの保存値を使ったことにするソース（取得時刻は時計の 7 時間前）
    - ``hourly``: 全時刻の値の上書き。``hourly_overrides``: 時刻ごとの値の上書き
    - ``daily_overrides``: 日ごとの値の上書き
    """
    now = clock()
    start = start_date if start_date is not None else clock.today()
    missing_set = set(missing)
    stale_set = set(stale)
    if SourceKind.TIDE in missing_set:
        tide = "none"
    forecast_ok = SourceKind.FORECAST not in missing_set
    marine_ok = SourceKind.MARINE not in missing_set
    has_tide = tide != "none"
    estimated = tide == "fallback"
    dates = [start + timedelta(days=i) for i in range(days)]

    # --- 時間別 ---
    base: dict[str, Any] = {**_DEFAULT_HOURLY, **(hourly or {})}
    overrides = {k.astimezone(JST): v for k, v in (hourly_overrides or {}).items()}
    rows: list[HourlyConditions] = []
    for day in dates:
        for hour in range(24):
            at = _at(day, hour)
            values: dict[str, Any] = dict(base)
            if not forecast_ok:
                values.update(dict.fromkeys(_FORECAST_FIELDS))
            if not marine_ok:
                values.update(dict.fromkeys(_MARINE_FIELDS))
            # 満潮 6 時・18 時、干潮 0 時・12 時付近の単純な正弦状の潮位（cm）
            tide_cm = 100.0 + 80.0 * (1 - abs((hour % 12) - 6) / 6) if has_tide else None
            values.setdefault("tide_cm", tide_cm)
            if not has_tide:
                values["tide_cm"] = None
            values.update(overrides.get(at, {}))
            rows.append(HourlyConditions(time=at, **values))

    # --- 日別 ---
    daily: list[DailyConditions] = []
    daily_extra = daily_overrides or {}
    for index, day in enumerate(dates):
        highs: list[TideExtreme] = []
        lows: list[TideExtreme] = []
        if has_tide:
            minute = 0 if estimated else 20
            highs = [
                TideExtreme(time=_at(day, 6, minute), tide_cm=180.0, estimated=estimated),
                TideExtreme(time=_at(day, 18, minute), tide_cm=175.0, estimated=estimated),
            ]
            lows = [
                TideExtreme(time=_at(day, 0, minute), tide_cm=20.0, estimated=estimated),
                TideExtreme(time=_at(day, 12, minute), tide_cm=25.0, estimated=estimated),
            ]
        values = {
            "date": day,
            "sunrise": _at(day, 6, 45),
            "sunset": _at(day, 16, 30),
            "moon_age_days": 10.5,
            "tide_phase": _TIDE_PHASES[index % len(_TIDE_PHASES)],
            "high_tides": highs,
            "low_tides": lows,
        }
        values.update(daily_extra.get(day, {}))
        daily.append(DailyConditions(**values))

    # --- 潮汐の出どころ ---
    station = TideStationRef(
        code=tide_station_code or "TK",
        name=None if tide_station_code else "東京",
        lat=None if tide_station_code else 35.65,
        lon=None if tide_station_code else 139.77,
        distance_km=None if tide_station_code else 8.4,
        selection=StationSelection.OVERRIDE if tide_station_code else StationSelection.NEAREST,
    )
    if tide == "jma":
        tide_info = TideInfo(
            source=TideSource.JMA,
            datum=TideDatum.JMA_TIDE_TABLE_DATUM,
            datum_label_ja="潮位表基準面",
            station=station,
            fallback_reason=None,
        )
    elif tide == "fallback":
        tide_info = TideInfo(
            source=TideSource.OPEN_METEO,
            datum=TideDatum.MSL,
            datum_label_ja="平均海面",
            station=None if fallback_reason is TideFallbackReason.NO_STATION_IN_RANGE else station,
            fallback_reason=fallback_reason,
        )
    else:
        tide_info = TideInfo(
            source=None, datum=None, datum_label_ja=None, station=None, fallback_reason=None
        )

    # --- ソースの取得状態（FORECAST, MARINE, TIDE の順に 3 件） ---
    stale_fetched_at = now - timedelta(hours=7)

    def status(kind: SourceKind, state: SourceState, message: str | None) -> SourceStatus:
        if state is SourceState.MISSING:
            return SourceStatus(
                source=kind, state=state, fetched_at=None, is_stale=False, message=message
            )
        is_stale = kind in stale_set
        fetched_at: datetime | None = stale_fetched_at if is_stale else now - timedelta(minutes=5)
        if kind is SourceKind.TIDE and tide == "jma":
            fetched_at = None  # 既知の不足: 気象庁の潮位の fetched_at は None
        return SourceStatus(
            source=kind, state=state, fetched_at=fetched_at, is_stale=is_stale, message=message
        )

    if tide == "jma":
        tide_status = status(SourceKind.TIDE, SourceState.OK, None)
    elif tide == "fallback":
        tide_status = status(SourceKind.TIDE, SourceState.FALLBACK, fallback_reason.value)
    else:
        tide_status = status(SourceKind.TIDE, SourceState.MISSING, "no tide data")
    sources = [
        status(
            SourceKind.FORECAST,
            SourceState.OK if forecast_ok else SourceState.MISSING,
            None if forecast_ok else "timeout",
        ),
        status(
            SourceKind.MARINE,
            SourceState.OK if marine_ok else SourceState.MISSING,
            None if marine_ok else "timeout",
        ),
        tide_status,
    ]

    # --- 格子点・出典 ---
    marine_grid: MarineGridPoint | None = None
    if marine_ok:
        distance_km = far_grid_km if far_grid_km is not None else 1.2
        marine_grid = MarineGridPoint(
            lat=round(lat, 1) + 0.05,
            lon=round(lon, 1) + 0.05,
            distance_km=distance_km,
            is_far=distance_km >= FAR_THRESHOLD_KM,
            far_threshold_km=FAR_THRESHOLD_KM,
        )
    attributions: list[Attribution] = []
    if forecast_ok or marine_ok or tide == "fallback":
        attributions.append(_attribution("open_meteo"))
    if tide == "jma":
        attributions.append(_attribution("jma"))

    return MarineConditions(
        schema_version=SCHEMA_VERSION,
        query=ConditionsQuery(
            lat=lat,
            lon=lon,
            start_date=start,
            end_date=dates[-1],
            tide_station_code=tide_station_code,
        ),
        generated_at=now,
        timezone="Asia/Tokyo",
        hourly=rows,
        daily=daily,
        marine_grid=marine_grid,
        tide=tide_info,
        sources=sources,
        attributions=attributions,
    )


@pytest.fixture
def make_conditions(fixed_clock: FixedClock) -> Callable[..., MarineConditions]:
    """``MarineConditions`` を組み立てる関数（引数は ``build_conditions`` を参照）。

    既定は固定時計の今日〜3 日後の 4 日分、気象庁潮位、全ソース正常。
    """

    def _make(**kwargs: Any) -> MarineConditions:
        return build_conditions(clock=fixed_clock, **kwargs)

    return _make


# --- フェイクの条件データサービス -----------------------------------------------


@dataclass(frozen=True)
class ConditionsCall:
    """フェイクへの 1 回の ``get_conditions`` 呼び出しの引数。"""

    lat: float
    lon: float
    start_date: date
    end_date: date
    tide_station_code: str | None


ResultOrError = MarineConditions | BaseException


@dataclass
class FakeConditionsProvider:
    """``ConditionsService.get_conditions`` と同じ形のフェイク（``ConditionsProvider`` を満たす）。

    - 引数の期間を共有の固定時計の「今日」で検証し、範囲外は ``ConditionsQueryError``
      （``date_out_of_range``）、順序不正は ``invalid_date_order`` を送出する（上流と同じ規則）
    - ``set_result(spot, value)`` で釣り場（座標）ごとの結果または送出する例外を指定する。
      指定がなければ要求値から ``build_conditions`` で組み立てる
    - ``calls`` に全呼び出し（失敗も含む）を記録し、``max_concurrency`` に同時実行数の最大値を残す。
      ``delay_s`` を正にすると呼び出し中に待機し、並行数の検証に使える
    """

    clock: FixedClock
    delay_s: float = 0.0
    calls: list[ConditionsCall] = field(default_factory=list)
    results: dict[tuple[float, float], ResultOrError] = field(default_factory=dict)
    active: int = 0
    max_concurrency: int = 0

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def set_result(self, spot: SpotDTO, value: ResultOrError) -> None:
        self.results[(spot.lat, spot.lon)] = value

    def calls_for(self, spot: SpotDTO) -> list[ConditionsCall]:
        return [c for c in self.calls if (c.lat, c.lon) == (spot.lat, spot.lon)]

    async def get_conditions(
        self,
        *,
        lat: float,
        lon: float,
        start_date: date,
        end_date: date,
        tide_station_code: str | None = None,
    ) -> MarineConditions:
        self.calls.append(ConditionsCall(lat, lon, start_date, end_date, tide_station_code))
        self.active += 1
        self.max_concurrency = max(self.max_concurrency, self.active)
        try:
            if self.delay_s > 0:
                await anyio.sleep(self.delay_s)
            else:
                await anyio.lowlevel.checkpoint()
            today = self.clock.today()
            if end_date < start_date:
                raise ConditionsQueryError("invalid_date_order", "end_date is before start_date")
            if start_date < today or end_date > today + timedelta(days=MAX_DAYS_AHEAD):
                raise ConditionsQueryError(
                    "date_out_of_range", "period must be within today and 3 days ahead"
                )
            result = self.results.get((lat, lon))
            if isinstance(result, BaseException):
                raise result
            if result is not None:
                return result
            return build_conditions(
                clock=self.clock,
                start_date=start_date,
                days=(end_date - start_date).days + 1,
                lat=lat,
                lon=lon,
                tide_station_code=tide_station_code,
            )
        finally:
            self.active -= 1


@pytest.fixture
def fake_conditions(fixed_clock: FixedClock) -> FakeConditionsProvider:
    """共有の固定時計を使うフェイクの条件データサービス。"""
    return FakeConditionsProvider(clock=fixed_clock)


# --- 設定と HTTP テスト用のアプリ -----------------------------------------------


@pytest.fixture
def comparison_config() -> ComparisonConfig:
    """同梱の既定設定（``get_comparison_config`` の差し替えに使う）。"""
    return load_comparison_config(DEFAULT_CONFIG_PATH)


@pytest.fixture
def clear_comparison_config_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """環境変数の設定パスを外し、設定のキャッシュを前後で消す（テスト間で設定を持ち越さない）。"""
    monkeypatch.delenv(CONFIG_PATH_ENV, raising=False)
    get_comparison_config.cache_clear()
    yield
    get_comparison_config.cache_clear()


@pytest.fixture
def comparison_app(
    test_settings: Settings,
    fixed_clock: FixedClock,
    comparison_config: ComparisonConfig,
    fake_conditions: FakeConditionsProvider,
    clear_comparison_config_cache: None,
) -> Iterator[FastAPI]:
    """釣り場機能＋比較機能のアプリ。時計・設定・条件データサービスを差し替える。"""
    app = create_app(test_settings, [SPOTS_FEATURE, COMPARISON_FEATURE])
    app.dependency_overrides[get_clock] = lambda: fixed_clock
    app.dependency_overrides[get_comparison_config] = lambda: comparison_config
    app.dependency_overrides[get_conditions_service] = lambda: fake_conditions
    try:
        yield app
    finally:
        app.state.engine.dispose()


@pytest.fixture
def comparison_client(comparison_app: FastAPI) -> Iterator[TestClient]:
    """lifespan（起動フックを含む）を実行する TestClient。"""
    with TestClient(comparison_app) as test_client:
        yield test_client


# --- ネットワーク遮断 -----------------------------------------------------------


@pytest.fixture(autouse=True)
def block_network() -> Iterator[respx.MockRouter]:
    """httpx の外部要求を遮断する（全テストで有効）。

    未登録の要求は ``AllMockedAssertionError`` になる。TestClient はアプリへ直接渡す独自の
    トランスポートを使うため影響を受けない。
    """
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as router:
        yield router
