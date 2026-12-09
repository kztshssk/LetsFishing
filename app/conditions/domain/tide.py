"""潮位ソースの決定とフォールバック時の満干推定（TideResolver）。I/O を持たない純粋関数。

潮位ソースは結果単位で 1 つに決め、気象庁の潮位と代替の潮位を混在させない（要件 5.3）。

- 要求日がすべて気象庁潮位表から得られたときだけ気象庁（潮位表基準面）を使う（要件 4.4, 4.5）
- 1 日でも欠ける場合は、期間全体を Open-Meteo Marine の海面高度（平均海面）に切り替える。
  理由は ``JmaTideLoad.failure``（なければ ``DATES_NOT_COVERED``）、地点がない場合は
  ``no_station_reason``（要件 5.1, 5.2）
- 代替時の満干は取得窓全体の時間別系列の極大・極小から推定し、要求日に入るものだけを
  ``estimated=True`` で返す（要件 5.4）
- どちらも得られなければ潮汐は欠損（要件 5.5）
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.conditions.models import (
    TIDE_DATUM_LABELS_JA,
    SourceState,
    TideDatum,
    TideExtreme,
    TideFallbackReason,
    TideInfo,
    TideSource,
    TideStationRef,
)
from app.conditions.parsing.jma_tide import JmaTideDay
from app.conditions.parsing.open_meteo import MarineSeries
from app.core.time import JST

_FALLBACK_REASON_TEXT_JA: dict[TideFallbackReason, str] = {
    TideFallbackReason.NO_STATION_IN_RANGE: "選択上限距離内に潮位観測地点がありません",
    TideFallbackReason.STATION_NOT_PUBLISHED: "潮位表に観測地点が掲載されていません",
    TideFallbackReason.FETCH_FAILED: "潮位表の取得に失敗しました",
    TideFallbackReason.INVALID_FORMAT: "潮位表の形式が不正です",
    TideFallbackReason.DATES_NOT_COVERED: "潮位表に期間内の一部の日付がありません",
}


@dataclass(frozen=True)
class JmaTideLoad:
    """気象庁潮位表のロード結果。"""

    days: Mapping[date, JmaTideDay]  # 取得・パースできた日
    failure: TideFallbackReason | None  # 年ファイル単位の失敗理由（最初のもの）


@dataclass(frozen=True)
class TideResolution:
    """潮位ソースの決定結果。``hourly_cm`` と満干は要求期間内だけを持つ。"""

    info: TideInfo
    hourly_cm: Mapping[datetime, float]  # 期間内の毎正時 → cm（値なしの時刻は含めない）
    highs: Mapping[date, list[TideExtreme]]  # 要求日ごと（欠損時は空のマッピング）
    lows: Mapping[date, list[TideExtreme]]
    state: SourceState  # OK / FALLBACK / MISSING
    message: str | None


def resolve_tide(
    dates: Sequence[date],
    station: TideStationRef | None,
    no_station_reason: TideFallbackReason | None,
    jma: JmaTideLoad | None,
    marine: MarineSeries | None,
) -> TideResolution:
    """潮位ソースを 1 つに決め、要求期間の時間別潮位と満干を返す。"""
    requested = sorted(set(dates))

    if jma is not None and all(d in jma.days for d in requested):
        return _from_jma(requested, station, jma)

    if jma is not None:
        reason = jma.failure or TideFallbackReason.DATES_NOT_COVERED
    else:
        reason = no_station_reason or TideFallbackReason.NO_STATION_IN_RANGE

    if marine is not None and any(v is not None for v in marine.sea_level_cm):
        return _from_marine(requested, station, reason, marine)

    return TideResolution(
        info=TideInfo(
            source=None,
            datum=None,
            datum_label_ja=None,
            station=station,
            fallback_reason=reason,
        ),
        hourly_cm={},
        highs={},
        lows={},
        state=SourceState.MISSING,
        message=f"潮汐データなし（{_FALLBACK_REASON_TEXT_JA[reason]}。海面高度も得られません）",
    )


def estimate_extremes(
    times: Sequence[datetime], values: Sequence[float | None]
) -> tuple[list[TideExtreme], list[TideExtreme]]:
    """時間別系列の極大・極小を満潮・干潮の推定値として返す（時刻昇順、``estimated=True``）。

    ``v[i-1] < v[i] >= v[i+1]`` を極大、``v[i-1] > v[i] <= v[i+1]`` を極小とする。
    平坦な頂上・谷はその最初の点を採る。両端の点と、前後に ``None`` を持つ点は対象外。
    要求日への絞り込みは呼び出し側（``resolve_tide``）で行う。
    """
    if len(times) != len(values):
        raise ValueError("times and values must have the same length")
    highs: list[TideExtreme] = []
    lows: list[TideExtreme] = []
    for i in range(1, len(values) - 1):
        prev, cur, nxt = values[i - 1], values[i], values[i + 1]
        if prev is None or cur is None or nxt is None:
            continue
        if prev < cur >= nxt:
            highs.append(TideExtreme(time=times[i], tide_cm=cur, estimated=True))
        elif prev > cur <= nxt:
            lows.append(TideExtreme(time=times[i], tide_cm=cur, estimated=True))
    return highs, lows


def _from_jma(
    requested: list[date], station: TideStationRef | None, jma: JmaTideLoad
) -> TideResolution:
    hourly: dict[datetime, float] = {}
    highs: dict[date, list[TideExtreme]] = {}
    lows: dict[date, list[TideExtreme]] = {}
    for d in requested:
        day = jma.days[d]
        midnight = datetime(d.year, d.month, d.day, tzinfo=JST)
        for hour, value in enumerate(day.hourly_cm):
            if value is not None:
                hourly[midnight + timedelta(hours=hour)] = float(value)
        highs[d] = [TideExtreme(time=t, tide_cm=cm, estimated=False) for t, cm in day.highs]
        lows[d] = [TideExtreme(time=t, tide_cm=cm, estimated=False) for t, cm in day.lows]
    datum = TideDatum.JMA_TIDE_TABLE_DATUM
    return TideResolution(
        info=TideInfo(
            source=TideSource.JMA,
            datum=datum,
            datum_label_ja=TIDE_DATUM_LABELS_JA[datum],
            station=station,
            fallback_reason=None,
        ),
        hourly_cm=hourly,
        highs=highs,
        lows=lows,
        state=SourceState.OK,
        message=None,
    )


def _from_marine(
    requested: list[date],
    station: TideStationRef | None,
    reason: TideFallbackReason,
    marine: MarineSeries,
) -> TideResolution:
    wanted = set(requested)
    hourly = {
        t: v
        for t, v in zip(marine.times, marine.sea_level_cm, strict=True)
        if v is not None and t.astimezone(JST).date() in wanted
    }
    all_highs, all_lows = estimate_extremes(marine.times, marine.sea_level_cm)
    datum = TideDatum.MSL
    return TideResolution(
        info=TideInfo(
            source=TideSource.OPEN_METEO,
            datum=datum,
            datum_label_ja=TIDE_DATUM_LABELS_JA[datum],
            station=station,
            fallback_reason=reason,
        ),
        hourly_cm=hourly,
        highs=_group_by_date(all_highs, requested),
        lows=_group_by_date(all_lows, requested),
        state=SourceState.FALLBACK,
        message=f"代替の潮位（海面高度・平均海面基準）を使用: {_FALLBACK_REASON_TEXT_JA[reason]}",
    )


def _group_by_date(
    extremes: list[TideExtreme], requested: list[date]
) -> dict[date, list[TideExtreme]]:
    grouped: dict[date, list[TideExtreme]] = {d: [] for d in requested}
    for e in extremes:
        d = e.time.astimezone(JST).date()
        if d in grouped:
            grouped[d].append(e)
    return grouped
