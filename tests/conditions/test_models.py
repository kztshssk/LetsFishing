"""公開 DTO・列挙・入力エラーの検証（タスク 1.2、要件 1.2, 4.5, 10.1, 10.2, 10.3）。

- naive な時刻を渡すと検証エラーになる（1.2）
- 日本語ラベル表がすべての列挙値を網羅する（4.5）
- 結果モデルを JSON 化すると時刻が ``+09:00`` 付きで出力され、形式の版と要求値のエコーを含む
  （1.2, 10.1, 10.3）
- DTO は不変で、欠損は ``None`` で表せる（10.2）
- 下流（spot-comparison）が ``app.conditions.models`` からインポートする名前がすべて存在する
"""

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from app.conditions import models
from app.conditions.models import (
    SCHEMA_VERSION,
    TIDE_DATUM_LABELS_JA,
    TIDE_PHASE_LABELS_JA,
    TIMEZONE_NAME,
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
from app.core.time import JST

T0 = datetime(2026, 12, 9, 0, 0, tzinfo=JST)


def _hourly(time: datetime = T0, **overrides: object) -> HourlyConditions:
    values: dict[str, object] = {
        "time": time,
        "wind_speed_ms": 3.2,
        "wind_direction_deg": 350.0,
        "wind_gust_ms": 6.1,
        "precipitation_mm": 0.0,
        "weather_code": 1,
        "wave_height_m": 0.8,
        "wave_direction_deg": 90.0,
        "wave_period_s": 5.5,
        "swell_wave_height_m": 0.4,
        "swell_wave_direction_deg": 120.0,
        "swell_wave_period_s": 8.0,
        "tide_cm": 120.0,
    }
    values.update(overrides)
    return HourlyConditions(**values)  # type: ignore[arg-type]


def _conditions() -> MarineConditions:
    return MarineConditions(
        schema_version=SCHEMA_VERSION,
        query=ConditionsQuery(
            lat=35.45,
            lon=139.65,
            start_date=date(2026, 12, 9),
            end_date=date(2026, 12, 9),
            tide_station_code="QS",
        ),
        generated_at=datetime(2026, 12, 9, 9, 0, tzinfo=JST),
        timezone="Asia/Tokyo",
        hourly=[_hourly(T0.replace(hour=h)) for h in range(24)],
        daily=[
            DailyConditions(
                date=date(2026, 12, 9),
                sunrise=datetime(2026, 12, 9, 6, 38, tzinfo=JST),
                sunset=datetime(2026, 12, 9, 16, 28, tzinfo=JST),
                moon_age_days=19.3,
                tide_phase=TidePhase.MIDDLE,
                high_tides=[
                    TideExtreme(
                        time=datetime(2026, 12, 9, 5, 12, tzinfo=JST),
                        tide_cm=172.0,
                        estimated=False,
                    )
                ],
                low_tides=[
                    TideExtreme(
                        time=datetime(2026, 12, 9, 11, 40, tzinfo=JST),
                        tide_cm=-3.0,
                        estimated=False,
                    )
                ],
            )
        ],
        marine_grid=MarineGridPoint(
            lat=35.4, lon=139.7, distance_km=6.1, is_far=True, far_threshold_km=5.0
        ),
        tide=TideInfo(
            source=TideSource.JMA,
            datum=TideDatum.JMA_TIDE_TABLE_DATUM,
            datum_label_ja=TIDE_DATUM_LABELS_JA[TideDatum.JMA_TIDE_TABLE_DATUM],
            station=TideStationRef(
                code="QS",
                name="東京",
                lat=35.65,
                lon=139.77,
                distance_km=22.4,
                selection=StationSelection.OVERRIDE,
            ),
            fallback_reason=None,
        ),
        sources=[
            SourceStatus(
                source=kind,
                state=SourceState.OK,
                fetched_at=datetime(2026, 12, 9, 8, 30, tzinfo=JST),
                is_stale=False,
                message=None,
            )
            for kind in (SourceKind.FORECAST, SourceKind.MARINE, SourceKind.TIDE)
        ],
        attributions=[
            Attribution(
                provider="open_meteo",
                text="Weather data by Open-Meteo.com",
                url="https://open-meteo.com/",
                license="CC BY 4.0",
            )
        ],
    )


# --- 下流向けの名前 -----------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "MarineConditions",
        "HourlyConditions",
        "DailyConditions",
        "TideExtreme",
        "MarineGridPoint",
        "TideInfo",
        "SourceStatus",
        "SourceKind",
        "SourceState",
        "TideSource",
        "TidePhase",
        "TideFallbackReason",
        "Attribution",
        "TIDE_PHASE_LABELS_JA",
        "ConditionsQueryError",
    ],
)
def test_downstream_names_exist(name: str) -> None:
    assert hasattr(models, name)


# --- 列挙と定数 ---------------------------------------------------------------


def test_schema_version_and_timezone_name() -> None:
    assert SCHEMA_VERSION == "1.0"
    assert TIMEZONE_NAME == "Asia/Tokyo"


def test_enum_values_are_english_identifiers() -> None:
    assert [m.value for m in TidePhase] == ["spring", "middle", "neap", "long", "young"]
    assert [m.value for m in SourceKind] == ["forecast", "marine", "tide"]
    assert [m.value for m in SourceState] == ["ok", "missing", "fallback"]
    assert [m.value for m in TideSource] == ["jma", "open_meteo"]
    assert [m.value for m in TideDatum] == ["jma_tide_table_datum", "msl"]
    assert [m.value for m in StationSelection] == ["override", "nearest"]
    assert [m.value for m in TideFallbackReason] == [
        "no_station_in_range",
        "station_not_published",
        "fetch_failed",
        "invalid_format",
        "dates_not_covered",
    ]


def test_tide_phase_labels_cover_all_members() -> None:
    assert set(TIDE_PHASE_LABELS_JA) == set(TidePhase)
    assert TIDE_PHASE_LABELS_JA == {
        TidePhase.SPRING: "大潮",
        TidePhase.MIDDLE: "中潮",
        TidePhase.NEAP: "小潮",
        TidePhase.LONG: "長潮",
        TidePhase.YOUNG: "若潮",
    }


def test_tide_datum_labels_cover_all_members() -> None:
    assert set(TIDE_DATUM_LABELS_JA) == set(TideDatum)
    assert TIDE_DATUM_LABELS_JA == {
        TideDatum.JMA_TIDE_TABLE_DATUM: "潮位表基準面",
        TideDatum.MSL: "平均海面",
    }


def test_label_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        TIDE_PHASE_LABELS_JA[TidePhase.SPRING] = "x"  # type: ignore[index]
    with pytest.raises(TypeError):
        TIDE_DATUM_LABELS_JA[TideDatum.MSL] = "x"  # type: ignore[index]


# --- 時刻の検証 ---------------------------------------------------------------


def test_naive_hourly_time_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _hourly(datetime(2026, 12, 9, 0, 0))


@pytest.mark.parametrize(
    "build",
    [
        lambda naive: TideExtreme(time=naive, tide_cm=100.0, estimated=False),
        lambda naive: DailyConditions(
            date=date(2026, 12, 9),
            sunrise=naive,
            sunset=None,
            moon_age_days=None,
            tide_phase=None,
            high_tides=[],
            low_tides=[],
        ),
        lambda naive: DailyConditions(
            date=date(2026, 12, 9),
            sunrise=None,
            sunset=naive,
            moon_age_days=None,
            tide_phase=None,
            high_tides=[],
            low_tides=[],
        ),
        lambda naive: SourceStatus(
            source=SourceKind.FORECAST,
            state=SourceState.OK,
            fetched_at=naive,
            is_stale=False,
            message=None,
        ),
        lambda naive: MarineConditions.model_validate(
            {**_conditions().model_dump(), "generated_at": naive}
        ),
    ],
)
def test_naive_datetimes_are_rejected_everywhere(build) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValidationError):
        build(datetime(2026, 12, 9, 6, 0))


def test_aware_non_jst_time_is_normalized_to_jst() -> None:
    row = _hourly(datetime(2026, 12, 8, 15, 0, tzinfo=UTC))
    assert row.time.utcoffset() == JST.utcoffset(row.time)
    assert row.time == datetime(2026, 12, 9, 0, 0, tzinfo=JST)
    assert row.time.hour == 0


# --- 不変性・欠損 -------------------------------------------------------------


def test_models_are_frozen() -> None:
    row = _hourly()
    with pytest.raises(ValidationError):
        row.wind_speed_ms = 1.0  # type: ignore[misc]


def test_missing_values_are_none() -> None:
    row = _hourly(
        wind_speed_ms=None,
        wind_direction_deg=None,
        wind_gust_ms=None,
        precipitation_mm=None,
        weather_code=None,
        wave_height_m=None,
        wave_direction_deg=None,
        wave_period_s=None,
        swell_wave_height_m=None,
        swell_wave_direction_deg=None,
        swell_wave_period_s=None,
        tide_cm=None,
    )
    dumped = row.model_dump()
    assert all(value is None for key, value in dumped.items() if key != "time")


def test_attribution_provider_is_restricted() -> None:
    with pytest.raises(ValidationError):
        Attribution(provider="osm", text="x", url="https://example.com", license=None)  # type: ignore[arg-type]


def test_timezone_literal_is_restricted() -> None:
    data = _conditions().model_dump()
    data["timezone"] = "UTC"
    with pytest.raises(ValidationError):
        MarineConditions.model_validate(data)


# --- JSON 化 ------------------------------------------------------------------


def test_json_dump_has_jst_offsets_version_and_query_echo() -> None:
    dumped = _conditions().model_dump(mode="json")

    assert dumped["schema_version"] == "1.0"
    assert dumped["timezone"] == "Asia/Tokyo"
    assert dumped["query"] == {
        "lat": 35.45,
        "lon": 139.65,
        "start_date": "2026-12-09",
        "end_date": "2026-12-09",
        "tide_station_code": "QS",
    }
    assert dumped["generated_at"] == "2026-12-09T09:00:00+09:00"
    assert dumped["hourly"][0]["time"] == "2026-12-09T00:00:00+09:00"
    assert dumped["hourly"][23]["time"] == "2026-12-09T23:00:00+09:00"
    day = dumped["daily"][0]
    assert day["sunrise"].endswith("+09:00")
    assert day["sunset"].endswith("+09:00")
    assert day["high_tides"][0]["time"] == "2026-12-09T05:12:00+09:00"
    assert day["low_tides"][0]["time"] == "2026-12-09T11:40:00+09:00"
    assert all(s["fetched_at"].endswith("+09:00") for s in dumped["sources"])
    assert dumped["tide"]["source"] == "jma"
    assert dumped["tide"]["datum"] == "jma_tide_table_datum"
    assert dumped["tide"]["datum_label_ja"] == "潮位表基準面"
    assert dumped["daily"][0]["tide_phase"] == "middle"


def test_json_round_trip() -> None:
    original = _conditions()
    restored = MarineConditions.model_validate_json(original.model_dump_json())
    assert restored == original


# --- 入力エラー ---------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "date_out_of_range",
        "invalid_date_order",
        "coordinate_out_of_range",
        "invalid_station_code",
    ],
)
def test_conditions_query_error_carries_code(code: str) -> None:
    err = ConditionsQueryError(code, "message")  # type: ignore[arg-type]
    assert isinstance(err, ValueError)
    assert err.code == code
    assert "message" in str(err)


def test_conditions_query_error_rejects_unknown_code() -> None:
    with pytest.raises(ValueError):
        ConditionsQueryError("unknown", "message")  # type: ignore[arg-type]
