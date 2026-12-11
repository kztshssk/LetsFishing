"""表示ラベル（Labels）の単体テスト（3.1, 3.2, 3.3, 3.4, 4.3, 8.3）。"""

import pytest

from app.comparison import labels
from app.comparison.labels import (
    SOURCE_KIND_LABELS_JA,
    TIDE_FALLBACK_REASON_LABELS_JA,
    TIDE_MOVEMENT_LABELS_JA,
    TIDE_PHASE_LABELS_JA,
    TIDE_SOURCE_LABELS_JA,
    WEATHER_CODE_LABELS_JA,
    WIND_RELATION_LABELS_JA,
    compass16_ja,
    weather_label,
)
from app.comparison.scoring import _WIND_RELATION_NAMES_JA, WindRelation
from app.comparison.tide_view import TideMovement
from app.conditions import models as conditions_models
from app.conditions.models import SourceKind, TideFallbackReason, TidePhase, TideSource

# --- 天気コード（3.3, 3.4） ---

EXPECTED_WEATHER = {
    0: "快晴",
    1: "晴れ",
    2: "晴れ時々曇り",
    3: "曇り",
    45: "霧",
    48: "着氷性の霧",
    51: "弱い霧雨",
    53: "霧雨",
    55: "強い霧雨",
    56: "弱い着氷性の霧雨",
    57: "強い着氷性の霧雨",
    61: "弱い雨",
    63: "雨",
    65: "強い雨",
    66: "弱い着氷性の雨",
    67: "強い着氷性の雨",
    71: "弱い雪",
    73: "雪",
    75: "強い雪",
    77: "霧雪",
    80: "弱いにわか雨",
    81: "にわか雨",
    82: "激しいにわか雨",
    85: "弱いにわか雪",
    86: "強いにわか雪",
    95: "雷雨",
    96: "雷雨（弱いひょう）",
    99: "雷雨（強いひょう）",
}


def test_weather_table_has_exactly_28_codes_with_design_names() -> None:
    assert len(EXPECTED_WEATHER) == 28
    assert dict(WEATHER_CODE_LABELS_JA) == EXPECTED_WEATHER


@pytest.mark.parametrize(("code", "name"), sorted(EXPECTED_WEATHER.items()))
def test_weather_label_known_codes(code: int, name: str) -> None:
    assert weather_label(code) == name


@pytest.mark.parametrize("code", [42, 4, 100, -1])
def test_weather_label_unknown_code_shows_number(code: int) -> None:
    assert weather_label(code) == f"天気コード {code}"


def test_weather_label_none_is_none() -> None:
    assert weather_label(None) is None


def test_weather_table_is_read_only() -> None:
    with pytest.raises(TypeError):
        WEATHER_CODE_LABELS_JA[42] = "x"  # type: ignore[index]


# --- 16 方位（3.1） ---

COMPASS = [
    "北",
    "北北東",
    "北東",
    "東北東",
    "東",
    "東南東",
    "南東",
    "南南東",
    "南",
    "南南西",
    "南西",
    "西南西",
    "西",
    "西北西",
    "北西",
    "北北西",
]


@pytest.mark.parametrize(
    ("deg", "name"),
    [
        (0.0, "北"),
        (11.24, "北"),
        (11.25, "北北東"),
        (22.5, "北北東"),
        (33.74, "北北東"),
        (33.75, "北東"),
        (90.0, "東"),
        (180.0, "南"),
        (270.0, "西"),
        (348.74, "北北西"),
        (348.75, "北"),
        (359.9, "北"),
        (360.0, "北"),
        (371.25, "北北東"),
        (-11.25, "北"),
        (-11.26, "北北西"),
        (0, "北"),
    ],
)
def test_compass16_boundaries(deg: float, name: str) -> None:
    assert compass16_ja(deg) == name


@pytest.mark.parametrize("index", range(16))
def test_compass16_centers_cover_all_16_names(index: int) -> None:
    assert compass16_ja(index * 22.5) == COMPASS[index]


def test_compass16_none_is_none() -> None:
    assert compass16_ja(None) is None


# --- 列挙値の表示名（3.1, 3.2, 4.3, 8.3） ---


def test_wind_relation_labels() -> None:
    assert dict(WIND_RELATION_LABELS_JA) == {
        WindRelation.ONSHORE: "向かい風",
        WindRelation.OFFSHORE: "追い風",
        WindRelation.CROSS: "横風",
    }


def test_wind_relation_labels_share_scoring_source_of_truth() -> None:
    # 採点の根拠文と画面の表示で同じ名前を使う（単一の定義を共有する）
    assert dict(WIND_RELATION_LABELS_JA) == dict(_WIND_RELATION_NAMES_JA)
    with pytest.raises(TypeError):
        WIND_RELATION_LABELS_JA[WindRelation.CROSS] = "x"  # type: ignore[index]


def test_tide_movement_labels() -> None:
    assert dict(TIDE_MOVEMENT_LABELS_JA) == {
        TideMovement.RISING: "上げ",
        TideMovement.FALLING: "下げ",
        TideMovement.NEAR_HIGH: "満潮付近",
        TideMovement.NEAR_LOW: "干潮付近",
    }


def test_source_kind_labels() -> None:
    assert dict(SOURCE_KIND_LABELS_JA) == {
        SourceKind.FORECAST: "気象（風・降水・天気）",
        SourceKind.MARINE: "波",
        SourceKind.TIDE: "潮汐",
    }


def test_tide_source_labels() -> None:
    assert dict(TIDE_SOURCE_LABELS_JA) == {
        TideSource.JMA: "気象庁潮位表",
        TideSource.OPEN_METEO: "代替値（Open-Meteo 海面高度）",
    }


def test_tide_fallback_reason_labels() -> None:
    assert dict(TIDE_FALLBACK_REASON_LABELS_JA) == {
        TideFallbackReason.NO_STATION_IN_RANGE: "近くに潮位表の観測地点がありません",
        TideFallbackReason.STATION_NOT_PUBLISHED: "観測地点の潮位表が公開されていません",
        TideFallbackReason.FETCH_FAILED: "潮位表を取得できませんでした",
        TideFallbackReason.INVALID_FORMAT: "潮位表の形式を読み取れませんでした",
        TideFallbackReason.DATES_NOT_COVERED: "潮位表に対象日が含まれていません",
    }


def test_tide_phase_labels_reuse_upstream_definition() -> None:
    # 潮回りは上流の表示名をそのまま使う（重複定義しない）
    assert TIDE_PHASE_LABELS_JA is conditions_models.TIDE_PHASE_LABELS_JA
    assert set(TIDE_PHASE_LABELS_JA) == set(TidePhase)


@pytest.mark.parametrize(
    ("mapping", "enum"),
    [
        (WIND_RELATION_LABELS_JA, WindRelation),
        (TIDE_MOVEMENT_LABELS_JA, TideMovement),
        (SOURCE_KIND_LABELS_JA, SourceKind),
        (TIDE_SOURCE_LABELS_JA, TideSource),
        (TIDE_FALLBACK_REASON_LABELS_JA, TideFallbackReason),
        (TIDE_PHASE_LABELS_JA, TidePhase),
    ],
)
def test_every_enum_member_has_a_nonempty_label(mapping, enum) -> None:
    assert set(mapping) == set(enum)
    assert all(isinstance(v, str) and v for v in mapping.values())


def test_labels_module_is_pure() -> None:
    # 純粋モジュール: I/O・HTTP クライアントへの依存を持たない
    source = labels.__loader__.get_source(labels.__name__)  # type: ignore[union-attr]
    assert source is not None
    for forbidden in ("httpx", "sqlalchemy", "open(", "fastapi"):
        assert forbidden not in source
