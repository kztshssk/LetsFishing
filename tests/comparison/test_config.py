"""採点・表示・取得の設定ファイルの読み込みと検証（タスク 1.2、要件 1.4, 2.6, 9.1〜9.5, 11.2）。

- 同梱の既定ファイルがそのまま検証を通り、design.md の既定値と一致すること
- 不正なファイル（欠落・型の誤り・範囲外・帯域の非昇順・時刻や帯の境界の順序の誤り・
  未知のキー・TOML の構文エラー・ファイルなし）で、項目のパスと理由を列挙した
  ``ComparisonConfigError`` になること
- 環境変数 ``LETSFISHING_COMPARISON_CONFIG_PATH`` のファイルが優先され、
  プロセス内では 1 回だけ読み込まれること
"""

import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.comparison import config as config_module
from app.comparison.config import (
    CONFIG_PATH_ENV,
    DEFAULT_CONFIG_PATH,
    Band,
    BandTable,
    ComparisonConfig,
    ComparisonConfigError,
    get_comparison_config,
    load_comparison_config,
    resolve_config_path,
)
from app.conditions.models import TidePhase
from app.spots.models import SpotType


def _default_raw() -> dict[str, Any]:
    with DEFAULT_CONFIG_PATH.open("rb") as f:
        return tomllib.load(f)


def _dump_toml(data: dict[str, Any]) -> str:
    """テスト用の最小 TOML 書き出し（テーブル・配列テーブル・スカラーのみ）。"""
    lines: list[str] = []

    def scalar(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return f'"{value}"'
        return repr(value)

    def emit(prefix: str, table: dict[str, Any]) -> None:
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict | list)}
        if prefix:
            lines.append(f"[{prefix}]")
        for key, value in scalars.items():
            lines.append(f"{key} = {scalar(value)}")
        for key, value in table.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                emit(path, value)
            elif isinstance(value, list):
                for item in value:
                    lines.append(f"[[{path}]]")
                    for k, v in item.items():
                        lines.append(f"{k} = {scalar(v)}")

    emit("", data)
    return "\n".join(lines) + "\n"


@pytest.fixture
def write_config(tmp_path: Path) -> Callable[[dict[str, Any]], Path]:
    def _write(data: dict[str, Any]) -> Path:
        path = tmp_path / "comparison.toml"
        path.write_text(_dump_toml(data), encoding="utf-8")
        return path

    return _write


@pytest.fixture
def clear_config_cache() -> Iterator[None]:
    get_comparison_config.cache_clear()
    yield
    get_comparison_config.cache_clear()


def _problems_for(path: Path) -> tuple[str, ...]:
    with pytest.raises(ComparisonConfigError) as exc_info:
        load_comparison_config(path)
    err = exc_info.value
    assert err.path == path
    assert err.problems
    # メッセージにすべての問題が列挙される
    for problem in err.problems:
        assert problem in str(err)
    return err.problems


def _has_problem(problems: tuple[str, ...], field_path: str) -> bool:
    return any(p.startswith(f"{field_path}: ") for p in problems)


# --- 同梱の既定ファイル -----------------------------------------------------------


def test_default_file_is_bundled_in_package() -> None:
    assert DEFAULT_CONFIG_PATH.name == "comparison_default.toml"
    assert DEFAULT_CONFIG_PATH.parent == Path(config_module.__file__).parent / "data"
    assert DEFAULT_CONFIG_PATH.is_file()


def test_default_file_has_operator_comments() -> None:
    text = DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")
    assert text.lstrip().startswith("#")
    assert CONFIG_PATH_ENV in text


def test_default_file_passes_validation_with_design_defaults() -> None:
    cfg = load_comparison_config(DEFAULT_CONFIG_PATH)
    assert isinstance(cfg, ComparisonConfig)
    s = cfg.scoring
    assert s.base_points == 50
    assert [(b.upper, b.points) for b in s.wind_speed.bands] == [
        (2.0, 10),
        (4.0, 5),
        (6.0, 0),
        (8.0, -10),
    ]
    assert s.wind_speed.above_points == -25
    wr = s.wind_relation
    assert (wr.onshore_max_deg, wr.offshore_min_deg, wr.min_wind_ms) == (45, 135, 2.0)
    assert (wr.onshore_points, wr.offshore_points) == (-10, 5)
    assert wr.type_weights.for_type(SpotType.BREAKWATER) == 1.0
    assert wr.type_weights.for_type(SpotType.ROCKY) == 1.5
    assert wr.type_weights.for_type(SpotType.SURF) == 1.5
    expected_wave = {
        SpotType.BREAKWATER: ([10, 5, -5], -20),
        SpotType.ROCKY: ([10, 0, -15], -30),
        SpotType.SURF: ([5, 5, -10], -25),
    }
    for spot_type, (points, above) in expected_wave.items():
        table = s.wave.for_type(spot_type)
        assert [b.upper for b in table.bands] == [0.5, 1.0, 1.5]
        assert [b.points for b in table.bands] == points
        assert table.above_points == above
    assert [(b.upper, b.points) for b in s.precipitation.bands] == [
        (0.0, 0),
        (1.0, -5),
        (3.0, -10),
    ]
    assert s.precipitation.above_points == -20
    assert (s.tide_movement.window_minutes, s.tide_movement.points) == (120, 8)
    assert {p: s.tide_phase.for_phase(p) for p in TidePhase} == {
        TidePhase.SPRING: 5,
        TidePhase.MIDDLE: 3,
        TidePhase.NEAP: 0,
        TidePhase.LONG: -3,
        TidePhase.YOUNG: -2,
    }
    assert (s.mazume.window_minutes, s.mazume.points) == (60, 10)
    d = cfg.display
    assert (d.max_spots, d.daytime_start_hour, d.daytime_end_hour) == (15, 4, 19)
    assert (d.good_min_score, d.fair_min_score, d.near_extreme_minutes) == (70, 40, 30)
    assert cfg.fetch.max_concurrent_spots == 4


def test_config_is_immutable() -> None:
    cfg = load_comparison_config(DEFAULT_CONFIG_PATH)
    with pytest.raises(ValidationError):
        cfg.display.max_spots = 3  # type: ignore[misc]


# --- 帯域表 -----------------------------------------------------------------


def test_band_table_points_for_uses_first_band_whose_upper_is_not_exceeded() -> None:
    table = BandTable(
        bands=(Band(upper=2.0, points=10), Band(upper=4.0, points=5)), above_points=-25
    )
    assert table.points_for(0.0) == (10, table.bands[0])
    assert table.points_for(2.0) == (10, table.bands[0])
    assert table.points_for(2.01) == (5, table.bands[1])
    assert table.points_for(4.0) == (5, table.bands[1])
    assert table.points_for(4.01) == (-25, None)


def test_band_table_rejects_non_ascending_upper() -> None:
    with pytest.raises(ValidationError):
        BandTable(bands=(Band(upper=2.0, points=0), Band(upper=2.0, points=0)), above_points=0)


# --- 不正なファイル ---------------------------------------------------------------


def test_non_ascending_wave_bands_report_band_path(
    write_config: Callable[[dict[str, Any]], Path],
) -> None:
    raw = _default_raw()
    raw["scoring"]["wave"]["rocky"]["bands"][1]["upper"] = 0.5  # 0.5 の次が 0.5
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.wave.rocky.bands.1.upper")


def test_descending_band_reports_each_offending_band(
    write_config: Callable[[dict[str, Any]], Path],
) -> None:
    raw = _default_raw()
    raw["scoring"]["wind_speed"]["bands"][2]["upper"] = 1.0
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.wind_speed.bands.2.upper")


def test_negative_band_upper_is_rejected(
    write_config: Callable[[dict[str, Any]], Path],
) -> None:
    raw = _default_raw()
    raw["scoring"]["precipitation"]["bands"][0]["upper"] = -1.0
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.precipitation.bands.0.upper")


def test_empty_bands_are_rejected(tmp_path: Path) -> None:
    raw = _default_raw()
    raw["scoring"]["precipitation"]["bands"] = []
    path = tmp_path / "c.toml"
    # 空配列は _dump_toml では出力されないため、明示的に空配列を書く
    text = _dump_toml(raw).replace(
        "[scoring.precipitation]\n", "[scoring.precipitation]\nbands = []\n"
    )
    path.write_text(text, encoding="utf-8")
    problems = _problems_for(path)
    assert _has_problem(problems, "scoring.precipitation.bands")


def test_missing_field_is_reported(write_config: Callable[[dict[str, Any]], Path]) -> None:
    raw = _default_raw()
    del raw["scoring"]["base_points"]
    del raw["fetch"]
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.base_points")
    assert _has_problem(problems, "fetch")


@pytest.mark.parametrize(
    ("section", "key", "value", "field_path"),
    [
        ("display", "max_spots", "15", "display.max_spots"),
        ("display", "max_spots", 15.5, "display.max_spots"),
        ("display", "daytime_start_hour", True, "display.daytime_start_hour"),
        ("fetch", "max_concurrent_spots", "4", "fetch.max_concurrent_spots"),
    ],
)
def test_wrong_type_is_reported(
    write_config: Callable[[dict[str, Any]], Path],
    section: str,
    key: str,
    value: Any,
    field_path: str,
) -> None:
    raw = _default_raw()
    raw[section][key] = value
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, field_path)


@pytest.mark.parametrize(
    ("mutate", "field_path"),
    [
        (lambda r: r["scoring"].__setitem__("base_points", 101), "scoring.base_points"),
        (lambda r: r["display"].__setitem__("max_spots", 0), "display.max_spots"),
        (lambda r: r["display"].__setitem__("daytime_end_hour", 24), "display.daytime_end_hour"),
        (
            lambda r: r["fetch"].__setitem__("max_concurrent_spots", 11),
            "fetch.max_concurrent_spots",
        ),
        (
            lambda r: r["scoring"]["wind_relation"].__setitem__("onshore_points", 5),
            "scoring.wind_relation.onshore_points",
        ),
        (
            lambda r: r["scoring"]["wind_relation"]["type_weights"].__setitem__("rocky", 6.0),
            "scoring.wind_relation.type_weights.rocky",
        ),
        (
            lambda r: r["scoring"]["wave"]["surf"]["bands"][0].__setitem__("points", 51),
            "scoring.wave.surf.bands.0.points",
        ),
        (
            lambda r: r["scoring"]["mazume"].__setitem__("window_minutes", 361),
            "scoring.mazume.window_minutes",
        ),
        (
            lambda r: r["scoring"]["tide_phase"].__setitem__("spring", -51),
            "scoring.tide_phase.spring",
        ),
        (
            lambda r: r["display"].__setitem__("near_extreme_minutes", 181),
            "display.near_extreme_minutes",
        ),
    ],
)
def test_out_of_range_value_is_reported(
    write_config: Callable[[dict[str, Any]], Path],
    mutate: Callable[[dict[str, Any]], None],
    field_path: str,
) -> None:
    raw = _default_raw()
    mutate(raw)
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, field_path)


def test_onshore_angle_not_below_offshore_angle_is_reported(
    write_config: Callable[[dict[str, Any]], Path],
) -> None:
    # 向かい風の上限角度が追い風の下限角度以上になる設定は、角度の範囲の誤りとして弾かれる
    raw = _default_raw()
    raw["scoring"]["wind_relation"]["onshore_max_deg"] = 135
    raw["scoring"]["wind_relation"]["offshore_min_deg"] = 90
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.wind_relation.onshore_max_deg")
    assert _has_problem(problems, "scoring.wind_relation.offshore_min_deg")


@pytest.mark.parametrize(("start", "end"), [(19, 4), (10, 10)])
def test_daytime_start_not_before_end_is_reported(
    write_config: Callable[[dict[str, Any]], Path], start: int, end: int
) -> None:
    raw = _default_raw()
    raw["display"]["daytime_start_hour"] = start
    raw["display"]["daytime_end_hour"] = end
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "display.daytime_end_hour")


@pytest.mark.parametrize(("fair", "good"), [(70, 40), (50, 50)])
def test_fair_score_not_below_good_score_is_reported(
    write_config: Callable[[dict[str, Any]], Path], fair: int, good: int
) -> None:
    raw = _default_raw()
    raw["display"]["fair_min_score"] = fair
    raw["display"]["good_min_score"] = good
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "display.fair_min_score")


def test_unknown_keys_are_reported(write_config: Callable[[dict[str, Any]], Path]) -> None:
    raw = _default_raw()
    raw["display"]["max_spot"] = 10
    raw["scoring"]["wave"]["pier"] = raw["scoring"]["wave"]["rocky"]
    raw["extra"] = {"x": 1}
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "display.max_spot")
    assert _has_problem(problems, "scoring.wave.pier")
    assert _has_problem(problems, "extra")


def test_multiple_problems_are_all_listed(
    write_config: Callable[[dict[str, Any]], Path],
) -> None:
    raw = _default_raw()
    raw["scoring"]["base_points"] = -1
    raw["scoring"]["wave"]["rocky"]["bands"][1]["upper"] = 0.4
    raw["display"]["daytime_start_hour"] = 20
    problems = _problems_for(write_config(raw))
    assert _has_problem(problems, "scoring.base_points")
    assert _has_problem(problems, "scoring.wave.rocky.bands.1.upper")
    assert _has_problem(problems, "display.daytime_end_hour")


def test_toml_syntax_error_includes_line_and_column(tmp_path: Path) -> None:
    path = tmp_path / "broken.toml"
    path.write_text("[display]\nmax_spots = = 3\n", encoding="utf-8")
    problems = _problems_for(path)
    assert len(problems) == 1
    assert "line 2" in problems[0]
    assert "column" in problems[0]


def test_missing_file_is_reported(tmp_path: Path) -> None:
    problems = _problems_for(tmp_path / "nope.toml")
    assert len(problems) == 1


def test_non_utf8_file_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "sjis.toml"
    path.write_bytes("# 設定\n".encode("cp932"))
    problems = _problems_for(path)
    assert len(problems) == 1


# --- 読み込み元の解決とキャッシュ -------------------------------------------------------


def test_resolve_config_path_defaults_to_bundled_file() -> None:
    assert resolve_config_path({}) == DEFAULT_CONFIG_PATH
    assert resolve_config_path({CONFIG_PATH_ENV: ""}) == DEFAULT_CONFIG_PATH


def test_resolve_config_path_prefers_env(tmp_path: Path) -> None:
    custom = tmp_path / "custom.toml"
    assert resolve_config_path({CONFIG_PATH_ENV: str(custom)}) == custom


def test_get_comparison_config_reads_env_file_once(
    monkeypatch: pytest.MonkeyPatch,
    write_config: Callable[[dict[str, Any]], Path],
    clear_config_cache: None,
) -> None:
    raw = _default_raw()
    raw["display"]["max_spots"] = 7
    path = write_config(raw)
    monkeypatch.setenv(CONFIG_PATH_ENV, str(path))

    first = get_comparison_config()
    assert first.display.max_spots == 7

    # プロセス内では 1 回だけ読む: ファイルを変更してもキャッシュされた設定が返る
    raw["display"]["max_spots"] = 9
    write_config(raw)
    assert get_comparison_config() is first

    # 「再起動」（キャッシュの破棄）で変更後の設定が反映される
    get_comparison_config.cache_clear()
    assert get_comparison_config().display.max_spots == 9


def test_get_comparison_config_uses_bundled_default_without_env(
    monkeypatch: pytest.MonkeyPatch, clear_config_cache: None
) -> None:
    monkeypatch.delenv(CONFIG_PATH_ENV, raising=False)
    assert get_comparison_config() == load_comparison_config(DEFAULT_CONFIG_PATH)


def test_get_comparison_config_raises_for_invalid_env_file(
    monkeypatch: pytest.MonkeyPatch,
    write_config: Callable[[dict[str, Any]], Path],
    clear_config_cache: None,
) -> None:
    raw = _default_raw()
    raw["display"]["max_spots"] = 0
    monkeypatch.setenv(CONFIG_PATH_ENV, str(write_config(raw)))
    with pytest.raises(ComparisonConfigError) as exc_info:
        get_comparison_config()
    assert "display.max_spots" in str(exc_info.value)
