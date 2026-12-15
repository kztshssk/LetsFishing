package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.Attribution;
import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.DailyConditions;
import com.letsfishing.conditions.HourlyConditions;
import com.letsfishing.conditions.MarineConditions;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.SourceStatuses;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideDatum;
import com.letsfishing.conditions.TideEvent;
import com.letsfishing.conditions.TideInfo;
import com.letsfishing.conditions.TideSource;
import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.conditions.WaveGrid;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * 取得した系列・潮位表と、天文の算出値から、要求の期間の結果を組み立てる（要件 1.1、1.2、3.2、3.3、5.1〜5.5、8.1、8.4、9.1〜9.3）。
 *
 * <ul>
 *   <li>時刻の軸は期間内の各日の 0〜23 時（Asia/Tokyo）。系列にない時刻の値は値なし
 *   <li>潮汐は design の「潮汐の決め方」のとおり。期間内の全日が潮位表からそろうときだけ気象庁の潮位を使い、そうでなければ海洋予報の海面高度（代替）、どちらもなければ値なし。1
 *       つの結果の中でソースを混ぜない
 *   <li>代替の満干は、期間全体の毎時潮位を 1 回で {@link TideExtremaEstimator} に渡して推定する（日の境目の満干を落とさないため）
 *   <li>日の出・日の入り、月齢、潮回りは外部ソースの成否によらず入れる
 *   <li>出典は使ったソースのものだけ
 * </ul>
 */
public final class ConditionsAssembler {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    private static final int HOURS_PER_DAY = 24;

    private static final double CM_PER_M = 100.0;

    private final double waveGridWarningDistanceKm;

    /**
     * @param waveGridWarningDistanceKm 波の格子点を遠方とみなす距離（km、要件 3.3）。設定値 {@code wave-grid-warning-distance-km}
     * @throws IllegalArgumentException 距離が正の有限の数でないとき
     */
    public ConditionsAssembler(double waveGridWarningDistanceKm) {
        if (!Double.isFinite(waveGridWarningDistanceKm) || waveGridWarningDistanceKm <= 0) {
            throw new IllegalArgumentException(
                    "waveGridWarningDistanceKm must be a finite positive number: " + waveGridWarningDistanceKm);
        }
        this.waveGridWarningDistanceKm = waveGridWarningDistanceKm;
    }

    /**
     * 予報の系列と取得状態の組。
     *
     * @param series 要求の期間をまかなう系列。値がなければ null
     * @param status そのソースの取得状態
     * @param <T> {@link WeatherSeries} か {@link MarineSeries}
     */
    public record Forecast<T>(@Nullable T series, SourceStatus status) {

        public Forecast {
            Objects.requireNonNull(status, "status must not be null");
        }
    }

    /**
     * 潮汐の材料（観測地点と潮位表）。
     *
     * @param station 選んだ（指定された）観測地点。なければ null
     * @param selection 観測地点の選ばれ方
     * @param years 期間に必要な年のうち、得られた潮位表の解析結果
     * @param unavailableReason 潮位表を得られなかった理由（地点がない、掲載なし、取得の失敗など）。なければ null
     * @param fetchedAt 潮位表の取得時刻。潮位表がなければ null
     */
    public record TideTables(
            @Nullable TideStationRef station,
            StationSelection selection,
            List<TideTableYear> years,
            @Nullable SourceProblem unavailableReason,
            @Nullable ZonedDateTime fetchedAt) {

        public TideTables {
            Objects.requireNonNull(selection, "selection must not be null");
            years = List.copyOf(years);
        }
    }

    /**
     * 結果を組み立てる。
     *
     * @param query 要求（検証済み）
     * @param weather 気象の系列と取得状態
     * @param marine 海洋予報の系列と取得状態
     * @param tide 潮汐の材料
     * @return 期間の日数 × 24 件の時間別と、期間の日数分の日別を持つ結果
     * @throws IllegalArgumentException 要求の開始日が終了日より後のとき
     */
    public MarineConditions assemble(
            ConditionsQuery query, Forecast<WeatherSeries> weather, Forecast<MarineSeries> marine, TideTables tide) {
        LocalDate start = query.startDate();
        LocalDate end = query.endDate();
        if (start.isAfter(end)) {
            throw new IllegalArgumentException("start date must not be after end date: " + start + " > " + end);
        }
        List<LocalDate> dates = start.datesUntil(end.plusDays(1)).toList();
        Tide resolved = resolveTide(dates, marine, tide);

        List<HourlyConditions> hourly = new ArrayList<>(dates.size() * HOURS_PER_DAY);
        for (LocalDate date : dates) {
            for (int hour = 0; hour < HOURS_PER_DAY; hour++) {
                hourly.add(hourly(date.atTime(hour, 0), weather.series(), marine.series(), resolved));
            }
        }
        List<DailyConditions> daily = new ArrayList<>(dates.size());
        for (LocalDate date : dates) {
            daily.add(daily(query.location(), date, resolved));
        }
        return new MarineConditions(
                MarineConditions.SCHEMA_VERSION,
                query,
                hourly,
                daily,
                new SourceStatuses(weather.status(), marine.status(), resolved.status()),
                waveGrid(query.location(), marine.series()),
                resolved.info(),
                attributions(weather.status(), marine.status(), resolved.info().source()));
    }

    private static HourlyConditions hourly(
            LocalDateTime time, @Nullable WeatherSeries weatherSeries, @Nullable MarineSeries marineSeries, Tide tide) {
        WeatherSeries.@Nullable Hour w =
                weatherSeries == null ? null : weatherSeries.at(time).orElse(null);
        MarineSeries.@Nullable Hour m =
                marineSeries == null ? null : marineSeries.at(time).orElse(null);
        return new HourlyConditions(
                time.atZone(TOKYO),
                w == null ? null : w.windSpeedMs(),
                w == null ? null : w.windDirectionDeg(),
                w == null ? null : w.windGustMs(),
                w == null ? null : w.precipitationMm(),
                w == null ? null : w.weatherCode(),
                m == null ? null : m.waveHeightM(),
                m == null ? null : m.waveDirectionDeg(),
                m == null ? null : m.wavePeriodS(),
                m == null ? null : m.swellWaveHeightM(),
                m == null ? null : m.swellWaveDirectionDeg(),
                m == null ? null : m.swellWavePeriodS(),
                tide.hourlyCm().get(time));
    }

    private static DailyConditions daily(Coordinates location, LocalDate date, Tide tide) {
        SunMoonCalculator.SunriseSunset sun = SunMoonCalculator.sunTimes(location, date);
        double moonAgeDays = SunMoonCalculator.moonAgeDays(date);
        return new DailyConditions(
                date,
                tide.highs().getOrDefault(date, List.of()),
                tide.lows().getOrDefault(date, List.of()),
                tide.estimated(),
                sun.sunrise(),
                sun.sunset(),
                moonAgeDays,
                TidePhaseTable.of(moonAgeDays));
    }

    private WaveGrid waveGrid(Coordinates location, @Nullable MarineSeries marineSeries) {
        if (marineSeries == null) {
            return new WaveGrid(null, null, false);
        }
        Coordinates gridPoint = marineSeries.gridPoint();
        double distanceKm = GeoDistance.distanceKm(location, gridPoint);
        return new WaveGrid(gridPoint, distanceKm, distanceKm >= waveGridWarningDistanceKm);
    }

    private static List<Attribution> attributions(
            SourceStatus weatherStatus, SourceStatus marineStatus, TideSource tideSource) {
        List<Attribution> attributions = new ArrayList<>();
        if (weatherStatus.state() == SourceState.OK
                || marineStatus.state() == SourceState.OK
                || tideSource == TideSource.OPEN_METEO_SEA_LEVEL) {
            attributions.add(SourceAttributions.OPEN_METEO);
        }
        if (tideSource == TideSource.JMA_TIDE_TABLE) {
            attributions.add(SourceAttributions.JMA_TIDE_TABLE);
        }
        return attributions;
    }

    // ---- 潮汐の決め方

    /** 決めた潮汐。毎時潮位と満干はすべて info のソースから作る。 */
    private record Tide(
            TideInfo info,
            SourceStatus status,
            Map<LocalDateTime, Double> hourlyCm,
            Map<LocalDate, List<TideEvent>> highs,
            Map<LocalDate, List<TideEvent>> lows,
            boolean estimated) {}

    private static Tide resolveTide(List<LocalDate> dates, Forecast<MarineSeries> marine, TideTables tide) {
        Optional<Tide> official = fromTideTables(dates, tide);
        if (official.isPresent()) {
            return official.get();
        }
        SourceProblem reason = fallbackReason(tide);
        MarineSeries marineSeries = marine.series();
        if (marineSeries != null && hasSeaLevel(dates, marineSeries)) {
            return fromSeaLevel(dates, marineSeries, marine.status(), tide, reason);
        }
        return new Tide(
                new TideInfo(TideSource.NONE, null, tide.station(), tide.selection(), reason),
                new SourceStatus(SourceState.MISSING, null, false, reason),
                Map.of(),
                Map.of(),
                Map.of(),
                false);
    }

    /** 期間内の全日が潮位表からそろうときだけ、気象庁の潮位にする（要件 4.4、4.5、5.3）。 */
    private static Optional<Tide> fromTideTables(List<LocalDate> dates, TideTables tide) {
        Map<LocalDateTime, Double> hourlyCm = new HashMap<>();
        Map<LocalDate, List<TideEvent>> highs = new HashMap<>();
        Map<LocalDate, List<TideEvent>> lows = new HashMap<>();
        for (LocalDate date : dates) {
            Optional<TideTableYear.Day> found = tide.years().stream()
                    .map(year -> year.day(date))
                    .flatMap(Optional::stream)
                    .findFirst();
            if (found.isEmpty() || !found.get().isComplete()) {
                return Optional.empty();
            }
            TideTableYear.Day day = found.get();
            for (int hour = 0; hour < HOURS_PER_DAY; hour++) {
                Integer cm = Objects.requireNonNull(day.tideCm().get(hour));
                hourlyCm.put(date.atTime(hour, 0), cm.doubleValue());
            }
            highs.put(date, day.highTides());
            lows.put(date, day.lowTides());
        }
        return Optional.of(new Tide(
                new TideInfo(
                        TideSource.JMA_TIDE_TABLE, TideDatum.TIDE_TABLE_DATUM, tide.station(), tide.selection(), null),
                new SourceStatus(SourceState.OK, tide.fetchedAt(), false, null),
                hourlyCm,
                highs,
                lows,
                false));
    }

    /** 気象庁の潮位を使えなかった理由。材料に理由がなければ、地点がないか、潮位表が期間の一部しかないかで決める。 */
    private static SourceProblem fallbackReason(TideTables tide) {
        SourceProblem reason = tide.unavailableReason();
        if (reason != null) {
            return reason;
        }
        return tide.station() == null ? SourceProblem.NO_STATION_NEARBY : SourceProblem.INCOMPLETE_TABLE;
    }

    private static boolean hasSeaLevel(List<LocalDate> dates, MarineSeries marineSeries) {
        for (LocalDate date : dates) {
            for (int hour = 0; hour < HOURS_PER_DAY; hour++) {
                if (seaLevelCm(marineSeries, date.atTime(hour, 0)) != null) {
                    return true;
                }
            }
        }
        return false;
    }

    /** 海洋予報の海面高度を代替の潮位にし、満干を推定する（要件 5.1、5.2、5.4）。 */
    private static Tide fromSeaLevel(
            List<LocalDate> dates,
            MarineSeries marineSeries,
            SourceStatus marineStatus,
            TideTables tide,
            SourceProblem reason) {
        LocalDate first = dates.getFirst();
        LocalDate last = dates.getLast();
        Map<LocalDateTime, Double> hourlyCm = new HashMap<>();
        for (LocalDate date : dates) {
            for (int hour = 0; hour < HOURS_PER_DAY; hour++) {
                LocalDateTime time = date.atTime(hour, 0);
                Double cm = seaLevelCm(marineSeries, time);
                if (cm != null) {
                    hourlyCm.put(time, cm);
                }
            }
        }

        // 期間の前後 1 日も系列にあれば含め、期間全体を 1 回で渡す。両端は極値にならないので、期間の初日 0 時と最終日 23 時の満干も拾える
        LocalDate seriesStart = first.minusDays(1);
        List<@Nullable Double> series = new ArrayList<>();
        for (LocalDateTime time = seriesStart.atStartOfDay();
                time.isBefore(last.plusDays(2).atStartOfDay());
                time = time.plusHours(1)) {
            series.add(seaLevelCm(marineSeries, time));
        }
        TideExtremaEstimator.Extrema extrema = TideExtremaEstimator.estimate(seriesStart, series);

        return new Tide(
                new TideInfo(
                        TideSource.OPEN_METEO_SEA_LEVEL,
                        TideDatum.MEAN_SEA_LEVEL,
                        tide.station(),
                        tide.selection(),
                        reason),
                new SourceStatus(SourceState.FALLBACK, marineStatus.fetchedAt(), marineStatus.stale(), reason),
                hourlyCm,
                byDate(extrema.highs(), dates),
                byDate(extrema.lows(), dates),
                true);
    }

    /**
     * その時刻の海面高度（cm）。m を cm に換算し、浮動小数点の端数（0.29 m → 28.999… cm など）が出ないよう 0.1 cm に丸める。
     */
    private static @Nullable Double seaLevelCm(MarineSeries marineSeries, LocalDateTime time) {
        Double meters =
                marineSeries.at(time).map(MarineSeries.Hour::seaLevelHeightMslM).orElse(null);
        return meters == null ? null : Math.round(meters * CM_PER_M * 10) / 10.0;
    }

    private static Map<LocalDate, List<TideEvent>> byDate(List<TideEvent> events, List<LocalDate> dates) {
        Map<LocalDate, List<TideEvent>> byDate = new HashMap<>();
        for (TideEvent event : events) {
            LocalDate date = event.time().toLocalDate();
            if (dates.contains(date)) {
                byDate.computeIfAbsent(date, d -> new ArrayList<>()).add(event);
            }
        }
        return byDate;
    }
}
