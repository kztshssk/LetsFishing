package com.letsfishing.conditions.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.DailyConditions;
import com.letsfishing.conditions.HourlyConditions;
import com.letsfishing.conditions.MarineConditions;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideDatum;
import com.letsfishing.conditions.TideEvent;
import com.letsfishing.conditions.TideSource;
import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.conditions.WaveGrid;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.function.IntFunction;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;

class ConditionsAssemblerTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    // 布良（千葉県館山市）付近
    private static final Coordinates LOCATION = new Coordinates(34.92, 139.83);

    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final LocalDate TOMORROW = TODAY.plusDays(1);

    private static final double WARNING_KM = 5.0;

    private static final ZonedDateTime WEATHER_FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 8, 0, 0, 0, TOKYO);
    private static final ZonedDateTime MARINE_FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 8, 5, 0, 0, TOKYO);
    private static final ZonedDateTime TIDE_FETCHED_AT = ZonedDateTime.of(2026, 1, 3, 9, 0, 0, 0, TOKYO);

    private static final SourceStatus WEATHER_OK = new SourceStatus(SourceState.OK, WEATHER_FETCHED_AT, false, null);
    private static final SourceStatus MARINE_OK = new SourceStatus(SourceState.OK, MARINE_FETCHED_AT, false, null);
    private static final SourceStatus MISSING_TIMEOUT =
            new SourceStatus(SourceState.MISSING, null, false, SourceProblem.TIMEOUT);

    private static final TideStationRef MERA = new TideStationRef("MR", "布良", new Coordinates(34.917, 139.833), 0.4);

    // 潮位表の毎時潮位は 100 cm 台、代替の潮位は平均海面から ±50 cm。値で出どころを見分ける
    private static final int TABLE_TIDE_BASE_CM = 100;

    private final ConditionsAssembler assembler = new ConditionsAssembler(WARNING_KM);

    // ---- 入力を作る

    private static ConditionsQuery query(LocalDate start, LocalDate end) {
        return new ConditionsQuery(LOCATION, start, end, null);
    }

    /** 窓の初日 0 時から 4 日分の気象。値は時刻の通し番号から作る。skipped の時刻は系列に含めない。 */
    private static WeatherSeries weather(LocalDate windowStart, LocalDateTime... skipped) {
        List<LocalDateTime> skip = List.of(skipped);
        List<WeatherSeries.Hour> hours = new ArrayList<>();
        for (int i = 0; i < 96; i++) {
            LocalDateTime time = windowStart.atStartOfDay().plusHours(i);
            if (!skip.contains(time)) {
                hours.add(new WeatherSeries.Hour(time, 1.0 + i, 90.0, 2.0 + i, 0.5, 3));
            }
        }
        return new WeatherSeries(hours);
    }

    /** 窓の初日 0 時から 4 日分の海洋予報。海面高度は seaLevelM(通し番号)。 */
    private static MarineSeries marine(
            Coordinates gridPoint, LocalDate windowStart, IntFunction<@Nullable Double> seaLevelM) {
        List<MarineSeries.Hour> hours = new ArrayList<>();
        for (int i = 0; i < 96; i++) {
            hours.add(new MarineSeries.Hour(
                    windowStart.atStartOfDay().plusHours(i), 1.2, 180.0, 7.5, 0.8, 170.0, 9.1, seaLevelM.apply(i)));
        }
        return new MarineSeries(gridPoint, hours);
    }

    /** 半日周潮の形の海面高度（m）。peakHour の時刻に極大 0.5 m。 */
    private static IntFunction<@Nullable Double> tideWave(int peakHour) {
        return i -> 0.5 * Math.cos(2 * Math.PI * (i - peakHour) / 12.42);
    }

    private static MarineSeries marineNear(IntFunction<@Nullable Double> seaLevelM) {
        return marine(new Coordinates(34.90, 139.83), TODAY, seaLevelM);
    }

    /** 潮位表の 1 日分。毎時潮位は TABLE_TIDE_BASE_CM ＋ 時、満潮 2 回・干潮 2 回。 */
    private static TideTableYear.Day tableDay(LocalDate date) {
        List<@Nullable Integer> tideCm = new ArrayList<>();
        for (int hour = 0; hour < 24; hour++) {
            tideCm.add(TABLE_TIDE_BASE_CM + hour);
        }
        return new TideTableYear.Day(
                date,
                tideCm,
                List.of(event(date, 5, 30, 160), event(date, 17, 45, 150)),
                List.of(event(date, 11, 10, 20), event(date, 23, 50, 30)));
    }

    private static TideEvent event(LocalDate date, int hour, int minute, double tideCm) {
        return new TideEvent(date.atTime(hour, minute).atZone(TOKYO), tideCm);
    }

    private static TideTableYear tableYear(int year, TideTableYear.Day... days) {
        Map<LocalDate, TideTableYear.Day> map = new TreeMap<>();
        for (TideTableYear.Day day : days) {
            map.put(day.date(), day);
        }
        return new TideTableYear("MR", year, map);
    }

    private static ConditionsAssembler.TideTables tables(TideTableYear... years) {
        return new ConditionsAssembler.TideTables(
                MERA, StationSelection.NEAREST, List.of(years), null, TIDE_FETCHED_AT);
    }

    private static ConditionsAssembler.TideTables noStation() {
        return new ConditionsAssembler.TideTables(
                null, StationSelection.NONE, List.of(), SourceProblem.NO_STATION_NEARBY, null);
    }

    private static <T> ConditionsAssembler.Forecast<T> ok(T series, SourceStatus status) {
        return new ConditionsAssembler.Forecast<>(series, status);
    }

    private static <T> ConditionsAssembler.Forecast<T> missing() {
        return new ConditionsAssembler.Forecast<>(null, MISSING_TIMEOUT);
    }

    private static ZonedDateTime at(LocalDate date, int hour) {
        return date.atTime(hour, 0).atZone(TOKYO);
    }

    private static List<@Nullable Double> tideCm(MarineConditions result) {
        List<@Nullable Double> values = new ArrayList<>();
        for (HourlyConditions hour : result.hourly()) {
            values.add(hour.tideCm());
        }
        return values;
    }

    // ---- 時刻の軸

    @Test
    void 時間別は期間の日数かける24件で各日0時から23時のAsiaTokyoの時刻の昇順() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY.plusDays(2)),
                ok(weather(TODAY), WEATHER_OK),
                ok(marineNear(tideWave(3)), MARINE_OK),
                noStation());

        assertThat(result.hourly()).hasSize(3 * 24);
        List<ZonedDateTime> expected = new ArrayList<>();
        for (int day = 0; day < 3; day++) {
            for (int hour = 0; hour < 24; hour++) {
                expected.add(at(TODAY.plusDays(day), hour));
            }
        }
        assertThat(result.hourly()).extracting(HourlyConditions::time).containsExactlyElementsOf(expected);
        assertThat(result.hourly()).allMatch(h -> h.time().getZone().equals(TOKYO));
        assertThat(result.daily())
                .extracting(DailyConditions::date)
                .containsExactly(TODAY, TODAY.plusDays(1), TODAY.plusDays(2));
        assertThat(result.schemaVersion()).isEqualTo(MarineConditions.SCHEMA_VERSION);
        assertThat(result.query()).isEqualTo(query(TODAY, TODAY.plusDays(2)));
    }

    @Test
    void 期間が1日なら時間別は24件() {
        MarineConditions result = assembler.assemble(query(TOMORROW, TOMORROW), missing(), missing(), noStation());

        assertThat(result.hourly()).hasSize(24);
        assertThat(result.daily()).hasSize(1);
        assertThat(result.hourly().get(0).time()).isEqualTo(at(TOMORROW, 0));
    }

    @Test
    void 系列の値を時刻に並べ系列にない時刻は値なしにする() {
        LocalDateTime skipped = TOMORROW.atTime(5, 0);
        MarineConditions result = assembler.assemble(
                query(TOMORROW, TOMORROW),
                ok(weather(TODAY, skipped), WEATHER_OK),
                ok(marineNear(tideWave(3)), MARINE_OK),
                noStation());

        // 窓の初日 0 時からの通し番号は、明日の 6 時なら 30
        HourlyConditions six = result.hourly().get(6);
        assertThat(six.windSpeedMs()).isEqualTo(31.0);
        assertThat(six.windDirectionDeg()).isEqualTo(90.0);
        assertThat(six.windGustMs()).isEqualTo(32.0);
        assertThat(six.precipitationMm()).isEqualTo(0.5);
        assertThat(six.weatherCode()).isEqualTo(3);
        assertThat(six.waveHeightM()).isEqualTo(1.2);
        assertThat(six.waveDirectionDeg()).isEqualTo(180.0);
        assertThat(six.wavePeriodS()).isEqualTo(7.5);
        assertThat(six.swellWaveHeightM()).isEqualTo(0.8);
        assertThat(six.swellWaveDirectionDeg()).isEqualTo(170.0);
        assertThat(six.swellWavePeriodS()).isEqualTo(9.1);

        HourlyConditions five = result.hourly().get(5);
        assertThat(five.windSpeedMs()).isNull();
        assertThat(five.windDirectionDeg()).isNull();
        assertThat(five.windGustMs()).isNull();
        assertThat(five.precipitationMm()).isNull();
        assertThat(five.weatherCode()).isNull();
        // 波は系列にあるので値がある
        assertThat(five.waveHeightM()).isEqualTo(1.2);
    }

    @Test
    void 系列の値なしは値なしのまま() {
        WeatherSeries withNull =
                new WeatherSeries(List.of(new WeatherSeries.Hour(TODAY.atTime(0, 0), null, null, null, null, null)));
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), ok(withNull, WEATHER_OK), missing(), noStation());

        HourlyConditions zero = result.hourly().get(0);
        assertThat(zero.windSpeedMs()).isNull();
        assertThat(zero.weatherCode()).isNull();
    }

    @Test
    void 系列が期間の一部しか含まないときは含まれる時刻だけ値がある() {
        // 前日に保存した 4 日分（昨日〜2 日後）を、今日〜3 日後の要求に使う
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY.plusDays(3)),
                ok(weather(TODAY.minusDays(1)), new SourceStatus(SourceState.OK, WEATHER_FETCHED_AT, true, null)),
                missing(),
                noStation());

        assertThat(result.hourly().subList(0, 72)).allMatch(h -> h.windSpeedMs() != null);
        assertThat(result.hourly().subList(72, 96)).allMatch(h -> h.windSpeedMs() == null);
    }

    // ---- 取得状態と格子点

    @Test
    void 気象と波の取得状態は受け取った状態をそのまま返す() {
        SourceStatus stale = new SourceStatus(SourceState.OK, WEATHER_FETCHED_AT, true, SourceProblem.RATE_LIMITED);
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), ok(weather(TODAY), stale), missing(), noStation());

        assertThat(result.statuses().weather()).isEqualTo(stale);
        assertThat(result.statuses().waves()).isEqualTo(MISSING_TIMEOUT);
    }

    @Test
    void 格子点の座標と指定座標からの距離を付け警告距離より近ければ警告しない() {
        Coordinates gridPoint = new Coordinates(34.90, 139.83);
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY), missing(), ok(marine(gridPoint, TODAY, tideWave(3)), MARINE_OK), noStation());

        double distance = GeoDistance.distanceKm(LOCATION, gridPoint);
        assertThat(distance).isLessThan(WARNING_KM);
        assertThat(result.waveGrid()).isEqualTo(new WaveGrid(gridPoint, distance, false));
    }

    @Test
    void 格子点が警告距離以上なら遠方の警告を立てる() {
        Coordinates gridPoint = new Coordinates(34.80, 139.83);
        double distance = GeoDistance.distanceKm(LOCATION, gridPoint);
        ConditionsAssembler exactlyAtDistance = new ConditionsAssembler(distance);

        MarineConditions atThreshold = exactlyAtDistance.assemble(
                query(TODAY, TODAY), missing(), ok(marine(gridPoint, TODAY, tideWave(3)), MARINE_OK), noStation());
        MarineConditions beyond = assembler.assemble(
                query(TODAY, TODAY), missing(), ok(marine(gridPoint, TODAY, tideWave(3)), MARINE_OK), noStation());

        assertThat(distance).isGreaterThan(WARNING_KM);
        assertThat(atThreshold.waveGrid().farFromLocation()).isTrue();
        assertThat(beyond.waveGrid()).isEqualTo(new WaveGrid(gridPoint, distance, true));
    }

    @Test
    void 海洋予報がなければ格子点は値なしで警告しない() {
        MarineConditions result = assembler.assemble(query(TODAY, TODAY), missing(), missing(), noStation());

        assertThat(result.waveGrid()).isEqualTo(new WaveGrid(null, null, false));
    }

    // ---- 潮汐: 気象庁

    @Test
    void 期間の全日が潮位表からそろうときは気象庁の潮位と満干を使う() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW),
                ok(weather(TODAY), WEATHER_OK),
                ok(marineNear(tideWave(3)), MARINE_OK),
                tables(tableYear(2026, tableDay(TODAY), tableDay(TOMORROW))));

        assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
        assertThat(result.tide().datum()).isEqualTo(TideDatum.TIDE_TABLE_DATUM);
        assertThat(result.tide().station()).isEqualTo(MERA);
        assertThat(result.tide().selection()).isEqualTo(StationSelection.NEAREST);
        assertThat(result.tide().fallbackReason()).isNull();
        assertThat(result.statuses().tide()).isEqualTo(new SourceStatus(SourceState.OK, TIDE_FETCHED_AT, false, null));

        assertThat(result.hourly().get(0).tideCm()).isEqualTo(100.0);
        assertThat(result.hourly().get(23).tideCm()).isEqualTo(123.0);
        assertThat(result.hourly().get(24 + 7).tideCm()).isEqualTo(107.0);

        DailyConditions tomorrow = result.daily().get(1);
        assertThat(tomorrow.highTides()).isEqualTo(tableDay(TOMORROW).highTides());
        assertThat(tomorrow.lowTides()).isEqualTo(tableDay(TOMORROW).lowTides());
        assertThat(tomorrow.tideEventsEstimated()).isFalse();
    }

    @Test
    void 年をまたぐ期間は2年分の潮位表を使う() {
        LocalDate newYearsEve = LocalDate.of(2026, 12, 31);
        LocalDate newYearsDay = LocalDate.of(2027, 1, 1);
        MarineConditions result = assembler.assemble(
                query(newYearsEve, newYearsDay),
                missing(),
                missing(),
                tables(tableYear(2026, tableDay(newYearsEve)), tableYear(2027, tableDay(newYearsDay))));

        assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
        assertThat(result.daily().get(1).highTides())
                .isEqualTo(tableDay(newYearsDay).highTides());
        assertThat(result.hourly().get(24).tideCm()).isEqualTo(100.0);
    }

    @Test
    void 指定された地点は選ばれ方を指定として返す() {
        TideStationRef specified = new TideStationRef("ZZ", null, null, null);
        ConditionsAssembler.TideTables tide = new ConditionsAssembler.TideTables(
                specified, StationSelection.SPECIFIED, List.of(), SourceProblem.NOT_PUBLISHED, null);

        MarineConditions result = assembler.assemble(query(TODAY, TODAY), missing(), missing(), tide);

        assertThat(result.tide().station()).isEqualTo(specified);
        assertThat(result.tide().selection()).isEqualTo(StationSelection.SPECIFIED);
    }

    // ---- 潮汐: 代替

    @Test
    void 一部の日だけ潮位表がそろうときは代替の潮位にして混ぜない() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW),
                missing(),
                ok(marineNear(tideWave(3)), MARINE_OK),
                tables(tableYear(2026, tableDay(TODAY))));

        assertThat(result.tide().source()).isEqualTo(TideSource.OPEN_METEO_SEA_LEVEL);
        assertThat(result.tide().datum()).isEqualTo(TideDatum.MEAN_SEA_LEVEL);
        assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.INCOMPLETE_TABLE);
        assertThat(result.tide().station()).isEqualTo(MERA);
        assertThat(result.statuses().tide())
                .isEqualTo(new SourceStatus(
                        SourceState.FALLBACK, MARINE_FETCHED_AT, false, SourceProblem.INCOMPLETE_TABLE));

        // 潮位表がある今日の分も含め、すべての時刻が代替の潮位（±50 cm）
        assertThat(tideCm(result)).hasSize(48).allMatch(v -> v != null && Math.abs(v) <= 50.0);
        assertThat(result.hourly().get(3).tideCm()).isEqualTo(50.0);
        // 今日の満干も潮位表の値ではなく推定値
        DailyConditions today = result.daily().get(0);
        assertThat(today.tideEventsEstimated()).isTrue();
        assertThat(today.highTides())
                .doesNotContainAnyElementsOf(tableDay(TODAY).highTides());
        assertThat(today.highTides()).extracting(TideEvent::time).contains(at(TODAY, 3));
    }

    @Test
    void 毎時潮位が欠けた日がある潮位表は不完全として代替にする() {
        List<@Nullable Integer> withGap = new ArrayList<>(Collections.nCopies(24, 100));
        withGap.set(12, null);
        TideTableYear.Day gapDay = new TideTableYear.Day(TOMORROW, withGap, List.of(), List.of());

        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW),
                missing(),
                ok(marineNear(tideWave(3)), MARINE_OK),
                tables(tableYear(2026, tableDay(TODAY), gapDay)));

        assertThat(result.tide().source()).isEqualTo(TideSource.OPEN_METEO_SEA_LEVEL);
        assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.INCOMPLETE_TABLE);
    }

    @Test
    void 代替の潮位は海面高度のmをcmに換算する() {
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), missing(), ok(marineNear(i -> 0.35), MARINE_OK), noStation());

        assertThat(tideCm(result)).containsOnly(35.0);
    }

    @Test
    void 代替のときは期間全体の系列から満干を推定し日の境目の満潮も落とさない() {
        // 明日の 0 時（通し番号 24）に満潮
        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW), missing(), ok(marineNear(tideWave(24)), MARINE_OK), noStation());

        DailyConditions today = result.daily().get(0);
        DailyConditions tomorrow = result.daily().get(1);
        assertThat(tomorrow.highTides()).extracting(TideEvent::time).first().isEqualTo(at(TOMORROW, 0));
        assertThat(tomorrow.highTides().get(0).tideCm()).isEqualTo(50.0);
        assertThat(today.highTides()).allMatch(e -> e.time().toLocalDate().equals(TODAY));
        assertThat(tomorrow.lowTides()).allMatch(e -> e.time().toLocalDate().equals(TOMORROW));
        assertThat(today.lowTides()).isNotEmpty();
        assertThat(today.tideEventsEstimated()).isTrue();
        assertThat(tomorrow.tideEventsEstimated()).isTrue();
    }

    @Test
    void 代替のとき期間の初日0時の満潮も系列があれば落とさない() {
        // 窓は昨日から。今日の 0 時（通し番号 24）に満潮
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY),
                missing(),
                ok(marine(new Coordinates(34.90, 139.83), TODAY.minusDays(1), tideWave(24)), MARINE_OK),
                noStation());

        assertThat(result.daily().get(0).highTides())
                .extracting(TideEvent::time)
                .first()
                .isEqualTo(at(TODAY, 0));
    }

    @Test
    void 代替の取得状態は海洋予報の取得時刻と古さと代替の理由を持つ() {
        SourceStatus staleMarine = new SourceStatus(SourceState.OK, MARINE_FETCHED_AT, true, SourceProblem.TIMEOUT);
        ConditionsAssembler.TideTables notPublished = new ConditionsAssembler.TideTables(
                MERA, StationSelection.NEAREST, List.of(), SourceProblem.NOT_PUBLISHED, null);

        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY), missing(), ok(marineNear(tideWave(3)), staleMarine), notPublished);

        assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.NOT_PUBLISHED);
        assertThat(result.statuses().tide())
                .isEqualTo(
                        new SourceStatus(SourceState.FALLBACK, MARINE_FETCHED_AT, true, SourceProblem.NOT_PUBLISHED));
    }

    @Test
    void 観測地点がなく理由もなければ近くに地点がないことを理由にする() {
        ConditionsAssembler.TideTables none =
                new ConditionsAssembler.TideTables(null, StationSelection.NONE, List.of(), null, null);

        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), missing(), ok(marineNear(tideWave(3)), MARINE_OK), none);

        assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.NO_STATION_NEARBY);
        assertThat(result.tide().selection()).isEqualTo(StationSelection.NONE);
        assertThat(result.tide().station()).isNull();
    }

    // ---- 潮汐: 欠損

    @Test
    void 潮位表も海面高度もなければ潮位と満干は値なしで潮汐は欠損() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW),
                ok(weather(TODAY), WEATHER_OK),
                missing(),
                tables(tableYear(2026, tableDay(TODAY))));

        assertThat(result.tide().source()).isEqualTo(TideSource.NONE);
        assertThat(result.tide().datum()).isNull();
        assertThat(result.tide().station()).isEqualTo(MERA);
        assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.INCOMPLETE_TABLE);
        assertThat(result.statuses().tide())
                .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.INCOMPLETE_TABLE));
        assertThat(tideCm(result)).hasSize(48).containsOnlyNulls();
        assertThat(result.daily()).allSatisfy(day -> {
            assertThat(day.highTides()).isEmpty();
            assertThat(day.lowTides()).isEmpty();
            assertThat(day.tideEventsEstimated()).isFalse();
        });
    }

    @Test
    void 海洋予報があっても期間の海面高度がすべて値なしなら潮汐は欠損() {
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), missing(), ok(marineNear(i -> null), MARINE_OK), noStation());

        assertThat(result.tide().source()).isEqualTo(TideSource.NONE);
        assertThat(result.statuses().tide().state()).isEqualTo(SourceState.MISSING);
        // 波の値は使える
        assertThat(result.hourly().get(0).waveHeightM()).isEqualTo(1.2);
    }

    @Test
    void すべてのソースが欠損でも日の出入りと月齢と潮回りは入る() {
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY.plusDays(2)), missing(), missing(), noStation());

        assertThat(result.statuses().weather().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.statuses().waves().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.statuses().tide().state()).isEqualTo(SourceState.MISSING);
        assertThat(result.hourly()).hasSize(72).allSatisfy(hour -> {
            assertThat(hour.windSpeedMs()).isNull();
            assertThat(hour.waveHeightM()).isNull();
            assertThat(hour.tideCm()).isNull();
        });
        assertThat(result.daily()).hasSize(3).allSatisfy(day -> {
            SunMoonCalculator.SunriseSunset sun = SunMoonCalculator.sunTimes(LOCATION, day.date());
            double moonAge = SunMoonCalculator.moonAgeDays(day.date());
            assertThat(day.sunrise()).isNotNull().isEqualTo(sun.sunrise());
            assertThat(day.sunset()).isNotNull().isEqualTo(sun.sunset());
            assertThat(day.moonAgeDays()).isEqualTo(moonAge);
            assertThat(day.tidePhase()).isEqualTo(TidePhaseTable.of(moonAge));
        });
        assertThat(result.attributions()).isEmpty();
    }

    // ---- 出典

    @Test
    void 出典は気象庁の潮位とOpenMeteoの予報を使えば両方() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY),
                ok(weather(TODAY), WEATHER_OK),
                ok(marineNear(tideWave(3)), MARINE_OK),
                tables(tableYear(2026, tableDay(TODAY))));

        assertThat(result.attributions())
                .containsExactly(SourceAttributions.OPEN_METEO, SourceAttributions.JMA_TIDE_TABLE);
    }

    @Test
    void 予報が欠損で気象庁の潮位だけを使えば出典は気象庁だけ() {
        MarineConditions result =
                assembler.assemble(query(TODAY, TODAY), missing(), missing(), tables(tableYear(2026, tableDay(TODAY))));

        assertThat(result.attributions()).containsExactly(SourceAttributions.JMA_TIDE_TABLE);
    }

    @Test
    void 代替の潮位を使えば潮位表の地点があっても出典に気象庁を含めない() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TOMORROW),
                missing(),
                ok(marineNear(tideWave(3)), MARINE_OK),
                tables(tableYear(2026, tableDay(TODAY))));

        assertThat(result.attributions()).containsExactly(SourceAttributions.OPEN_METEO);
    }

    @Test
    void 気象だけを古い保存結果で使ってもOpenMeteoの出典を含める() {
        MarineConditions result = assembler.assemble(
                query(TODAY, TODAY),
                ok(weather(TODAY), new SourceStatus(SourceState.OK, WEATHER_FETCHED_AT, true, SourceProblem.TIMEOUT)),
                missing(),
                noStation());

        assertThat(result.attributions()).containsExactly(SourceAttributions.OPEN_METEO);
    }

    // ---- 引数

    @Test
    void 警告距離は正の有限の数() {
        assertThatThrownBy(() -> new ConditionsAssembler(0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ConditionsAssembler(Double.NaN)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 期間の開始日が終了日より後なら組み立てない() {
        assertThatThrownBy(() -> assembler.assemble(query(TOMORROW, TODAY), missing(), missing(), noStation()))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 入力の組は取得状態と選ばれ方を必須にする() {
        SourceStatus noStatus = null;
        StationSelection noSelection = null;

        assertThatThrownBy(() -> new ConditionsAssembler.Forecast<WeatherSeries>(null, noStatus))
                .isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new ConditionsAssembler.TideTables(null, noSelection, List.of(), null, null))
                .isInstanceOf(NullPointerException.class);
    }
}
