package com.letsfishing.conditions.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.DailyConditions;
import com.letsfishing.conditions.HourlyConditions;
import com.letsfishing.conditions.InvalidConditionsQueryException;
import com.letsfishing.conditions.MarineConditions;
import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideSource;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.SourceAttributions;
import com.letsfishing.conditions.domain.TideStation;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.BrokenBarrierException;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.RepeatedTest;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;

/**
 * 条件データのユースケース（design「MarineConditionsService」「条件データの要求」、要件 1.1、1.7、6.5、8.2、8.4、9.4）。
 *
 * <p>取得の方針（{@link CachedForecastSource}、{@link TideTableSource}）は本物を使い、出力 port だけをフェイクにする。フェイクの取得は結果を積んでいないのに呼ばれると例外を投げる。
 */
class MarineConditionsServiceTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime NOW = TODAY.atTime(9, 0).atZone(TOKYO);
    private static final Clock CLOCK = Clock.fixed(NOW.toInstant(), TOKYO);

    /** 保存期間 2 時間、許容期間 12 時間、控える期間 5 分、掲載なし 24 時間、警告距離 5 km、上限距離 50 km（既定値）。 */
    private static final ConditionsSettings SETTINGS = new ConditionsSettings(
            Duration.ofHours(2), Duration.ofHours(12), Duration.ofMinutes(5), Duration.ofHours(24), 5, 50);

    private static final Coordinates NEAR_MERA = new Coordinates(34.92, 139.83);
    private static final Coordinates GRID_POINT = new Coordinates(34.9, 139.8);
    private static final TideStation MERA = TideStation.ofDegreesMinutes("MR", "布良", 34, 55, 139, 50);

    /** 布良の近く・今日〜明日・地点 MR の指定。 */
    private static final ConditionsQuery QUERY = new ConditionsQuery(NEAR_MERA, TODAY, TODAY.plusDays(1), "MR");

    private static final WeatherSeries WEATHER = new WeatherSeries(windowHours()
            .map(time -> new WeatherSeries.Hour(time, 3.0, 180.0, 5.0, 0.0, 1))
            .toList());
    private static final MarineSeries MARINE = new MarineSeries(
            GRID_POINT,
            windowHours()
                    .map(time -> new MarineSeries.Hour(time, 1.2, 90.0, 8.0, 0.8, 100.0, 10.0, 0.3))
                    .toList());

    private final InMemoryForecastCache forecastCache = new InMemoryForecastCache();
    private final FakeWeatherForecastFetcher weatherFetcher = new FakeWeatherForecastFetcher();
    private final FakeMarineForecastFetcher marineFetcher = new FakeMarineForecastFetcher();
    private final FakeTideTableFetcher tideFetcher = new FakeTideTableFetcher();
    private final InMemoryTideTableCache tideCache = new InMemoryTideTableCache();
    private final InMemoryTideStationRepository stations = new InMemoryTideStationRepository().with(MERA);

    /** 取得の窓（今日〜3 日後）の毎時。 */
    private static Stream<java.time.LocalDateTime> windowHours() {
        return TODAY.datesUntil(TODAY.plusDays(4))
                .flatMap(date -> Stream.iterate(date.atStartOfDay(), time -> time.plusHours(1))
                        .limit(24));
    }

    /** 指定の日を毎時潮位 100 cm、満干なしで載せた潮位表のテキスト（1 日 136 文字の行）。 */
    private static String table(String stationCode, LocalDate... dates) {
        return Arrays.stream(dates)
                .map(date -> "100".repeat(24)
                        + String.format("%2d%2d%2d", date.getYear() % 100, date.getMonthValue(), date.getDayOfMonth())
                        + stationCode
                        + "9999999".repeat(8))
                .collect(Collectors.joining("\n", "", "\n"));
    }

    /** 2026-12-13〜2026-12-31 を載せた布良の潮位表。 */
    private static String mera2026() {
        return table(
                "MR",
                LocalDate.of(2026, 12, 13).datesUntil(LocalDate.of(2027, 1, 1)).toArray(LocalDate[]::new));
    }

    private MarineConditionsService service() {
        return service(weatherFetcher, marineFetcher, tideFetcher);
    }

    private MarineConditionsService service(
            WeatherForecastFetcher weather, MarineForecastFetcher marine, TideTableFetcher tide) {
        return new MarineConditionsService(
                CachedForecastSource.weather(weather, forecastCache, SETTINGS, CLOCK),
                CachedForecastSource.marine(marine, forecastCache, SETTINGS, CLOCK),
                new TideTableSource(tide, tideCache, stations, SETTINGS, CLOCK),
                SETTINGS,
                CLOCK);
    }

    private void weatherSucceeds() {
        weatherFetcher.willReturn(new FetchResult.Fetched<>(WEATHER, NOW));
    }

    private void marineSucceeds() {
        marineFetcher.willReturn(new FetchResult.Fetched<>(MARINE, NOW));
    }

    private void tideSucceeds() {
        tideFetcher.willReturn("MR", 2026, new TideTableFetcher.TideTableFetch.Found(mera2026(), NOW));
    }

    private static SourceStatus missing(SourceProblem problem) {
        return new SourceStatus(SourceState.MISSING, null, false, problem);
    }

    private static final SourceStatus OK_NOW = new SourceStatus(SourceState.OK, NOW, false, null);

    @Nested
    class すべてのソースを取得できる {

        @Test
        void 期間の時間別と日別を気象と波と気象庁の潮位で組み立てる() {
            weatherSucceeds();
            marineSucceeds();
            tideSucceeds();

            MarineConditions result = service().get(QUERY);

            assertThat(result.query()).isEqualTo(QUERY);
            assertThat(result.hourly()).hasSize(48);
            assertThat(result.daily()).extracting(DailyConditions::date).containsExactly(TODAY, TODAY.plusDays(1));
            assertThat(result.hourly()).allSatisfy(hour -> {
                assertThat(hour.windSpeedMs()).isEqualTo(3.0);
                assertThat(hour.waveHeightM()).isEqualTo(1.2);
                assertThat(hour.tideCm()).isEqualTo(100.0);
            });
            assertThat(result.statuses().weather()).isEqualTo(OK_NOW);
            assertThat(result.statuses().waves()).isEqualTo(OK_NOW);
            assertThat(result.statuses().tide().state()).isEqualTo(SourceState.OK);
            assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
            assertThat(result.tide().selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.waveGrid().gridPoint()).isEqualTo(GRID_POINT);
            assertThat(result.attributions())
                    .containsExactlyInAnyOrder(SourceAttributions.OPEN_METEO, SourceAttributions.JMA_TIDE_TABLE);
        }

        @Test
        void 予報は今日から3日後までの窓で取得し潮位表は期間の年を取得する() {
            weatherSucceeds();
            marineSucceeds();
            tideSucceeds();

            service().get(new ConditionsQuery(NEAR_MERA, TODAY.plusDays(2), TODAY.plusDays(3), "MR"));

            FakeForecastFetcher.Call window = new FakeForecastFetcher.Call(NEAR_MERA, TODAY, TODAY.plusDays(3));
            assertThat(weatherFetcher.calls()).containsExactly(window);
            assertThat(marineFetcher.calls()).containsExactly(window);
            assertThat(tideFetcher.calls()).containsExactly(new FakeTideTableFetcher.Call("MR", 2026));
        }
    }

    @Nested
    class 一部のソースの失敗 {

        @Test
        void 気象だけ失敗しても波と潮汐の値と状態を返す() {
            weatherFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.TIMEOUT, null));
            marineSucceeds();
            tideSucceeds();

            MarineConditions result = service().get(QUERY);

            assertThat(result.statuses().weather()).isEqualTo(missing(SourceProblem.TIMEOUT));
            assertThat(result.statuses().waves()).isEqualTo(OK_NOW);
            assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
            assertThat(result.hourly())
                    .extracting(HourlyConditions::windSpeedMs)
                    .containsOnlyNulls();
            assertThat(result.hourly())
                    .extracting(HourlyConditions::waveHeightM)
                    .containsOnly(1.2);
            assertThat(result.hourly()).extracting(HourlyConditions::tideCm).containsOnly(100.0);
        }

        @Test
        void 海洋だけ失敗しても気象と潮汐の値と状態を返す() {
            weatherSucceeds();
            marineFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.RATE_LIMITED, null));
            tideSucceeds();

            MarineConditions result = service().get(QUERY);

            assertThat(result.statuses().weather()).isEqualTo(OK_NOW);
            assertThat(result.statuses().waves()).isEqualTo(missing(SourceProblem.RATE_LIMITED));
            assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
            assertThat(result.hourly())
                    .extracting(HourlyConditions::windSpeedMs)
                    .containsOnly(3.0);
            assertThat(result.hourly())
                    .extracting(HourlyConditions::waveHeightM)
                    .containsOnlyNulls();
        }

        @Test
        void 潮位表だけ失敗すると気象と波を返し潮位は海面高度の代替になる() {
            weatherSucceeds();
            marineSucceeds();
            tideFetcher.willReturn(
                    "MR", 2026, new TideTableFetcher.TideTableFetch.Failed(SourceProblem.UPSTREAM_ERROR));

            MarineConditions result = service().get(QUERY);

            assertThat(result.statuses().weather()).isEqualTo(OK_NOW);
            assertThat(result.statuses().waves()).isEqualTo(OK_NOW);
            assertThat(result.statuses().tide().state()).isEqualTo(SourceState.FALLBACK);
            assertThat(result.tide().source()).isEqualTo(TideSource.OPEN_METEO_SEA_LEVEL);
            assertThat(result.tide().fallbackReason()).isEqualTo(SourceProblem.UPSTREAM_ERROR);
            assertThat(result.hourly()).extracting(HourlyConditions::tideCm).containsOnly(30.0);
        }
    }

    /** 外部ソースの失敗は取得の方針が取得状態に変える。Service に届く実行時例外は想定外の失敗（バグ）なので、欠損にせずそのまま上げる。 */
    @Nested
    class 想定外の例外 {

        @Test
        void 気象の取得が投げた想定外の例外を呼び出し元にそのまま上げる() {
            RuntimeException bug = new IllegalStateException("bug in weather fetch");
            marineSucceeds();
            tideSucceeds();
            MarineConditionsService service = service(
                    (location, start, end) -> {
                        throw bug;
                    },
                    marineFetcher,
                    tideFetcher);

            assertThatThrownBy(() -> service.get(QUERY)).isSameAs(bug);
        }

        @Test
        void 潮位表の取得が投げた想定外の例外を呼び出し元にそのまま上げる() {
            RuntimeException bug = new IllegalArgumentException("bug in tide fetch");
            weatherSucceeds();
            marineSucceeds();
            MarineConditionsService service = service(weatherFetcher, marineFetcher, (stationCode, year) -> {
                throw bug;
            });

            assertThatThrownBy(() -> service.get(QUERY)).isSameAs(bug);
        }
    }

    @Nested
    class すべてのソースの失敗 {

        @Test
        void 算出値とすべてのソースが欠損である結果を返す() {
            weatherFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.UPSTREAM_ERROR, null));
            marineFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.TIMEOUT, null));
            tideFetcher.willReturn("MR", 2026, new TideTableFetcher.TideTableFetch.Failed(SourceProblem.TIMEOUT));

            MarineConditions result = service().get(QUERY);

            assertThat(result.statuses().weather().state()).isEqualTo(SourceState.MISSING);
            assertThat(result.statuses().waves().state()).isEqualTo(SourceState.MISSING);
            assertThat(result.statuses().tide().state()).isEqualTo(SourceState.MISSING);
            assertThat(result.tide().source()).isEqualTo(TideSource.NONE);
            assertThat(result.hourly()).hasSize(48).allSatisfy(hour -> {
                assertThat(hour.windSpeedMs()).isNull();
                assertThat(hour.waveHeightM()).isNull();
                assertThat(hour.tideCm()).isNull();
            });
            assertThat(result.daily()).hasSize(2).allSatisfy(day -> {
                assertThat(day.sunrise()).isNotNull();
                assertThat(day.sunset()).isNotNull();
                assertThat(day.tidePhase()).isNotNull();
            });
            assertThat(result.attributions()).isEmpty();
        }
    }

    @Nested
    class 要求の検証 {

        @Test
        void Clockの今日より前の日を含む要求は業務例外にして取得しない() {
            ConditionsQuery yesterday = new ConditionsQuery(NEAR_MERA, TODAY.minusDays(1), TODAY, "MR");

            assertThatThrownBy(() -> service().get(yesterday))
                    .isInstanceOf(InvalidConditionsQueryException.class)
                    .extracting(e -> ((InvalidConditionsQueryException) e).code())
                    .isEqualTo(InvalidConditionsQueryException.OUT_OF_WINDOW);
            assertThat(weatherFetcher.calls()).isEmpty();
            assertThat(marineFetcher.calls()).isEmpty();
            assertThat(tideFetcher.calls()).isEmpty();
        }

        @Test
        void Clockの今日から3日後までは受け付ける() {
            weatherSucceeds();
            marineSucceeds();
            tideSucceeds();

            MarineConditions result =
                    service().get(new ConditionsQuery(NEAR_MERA, TODAY.plusDays(3), TODAY.plusDays(3), null));

            assertThat(result.daily()).extracting(DailyConditions::date).containsExactly(TODAY.plusDays(3));
        }

        @Test
        void 地点コードの形式の誤りは業務例外にする() {
            ConditionsQuery invalid = new ConditionsQuery(NEAR_MERA, TODAY, TODAY, "mr");

            assertThatThrownBy(() -> service().get(invalid))
                    .isInstanceOf(InvalidConditionsQueryException.class)
                    .extracting(e -> ((InvalidConditionsQueryException) e).code())
                    .isEqualTo(InvalidConditionsQueryException.INVALID_STATION_CODE);
        }
    }

    @Nested
    class 並行の取得 {

        /** 3 つの取得がそろうまで待つ。順に取得すると、最初の取得が待ちきれずに失敗する。 */
        private final CyclicBarrier allThree = new CyclicBarrier(3);

        private void awaitOthers() {
            try {
                allThree.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException(e);
            } catch (BrokenBarrierException | TimeoutException e) {
                throw new IllegalStateException("fetches did not run concurrently", e);
            }
        }

        @RepeatedTest(5)
        void 気象と海洋と潮位表を同時に取得する() {
            MarineConditionsService concurrent = service(
                    (location, start, end) -> {
                        awaitOthers();
                        return new FetchResult.Fetched<>(WEATHER, NOW);
                    },
                    (location, start, end) -> {
                        awaitOthers();
                        return new FetchResult.Fetched<>(MARINE, NOW);
                    },
                    (stationCode, year) -> {
                        awaitOthers();
                        return new TideTableFetcher.TideTableFetch.Found(mera2026(), NOW);
                    });

            MarineConditions result = concurrent.get(QUERY);

            assertThat(result.statuses().weather()).isEqualTo(OK_NOW);
            assertThat(result.statuses().waves()).isEqualTo(OK_NOW);
            assertThat(result.tide().source()).isEqualTo(TideSource.JMA_TIDE_TABLE);
        }

        @Test
        void 取得のスレッドに呼び出し元のログの文脈を引き継ぐ() {
            AtomicReference<@Nullable String> seen = new AtomicReference<>();
            MarineConditionsService service = service(
                    (location, start, end) -> {
                        seen.set(MDC.get("requestId"));
                        return new FetchResult.Fetched<>(WEATHER, NOW);
                    },
                    marineFetcher,
                    tideFetcher);
            marineSucceeds();
            tideSucceeds();

            MDC.put("requestId", "req-1");
            try {
                service.get(QUERY);
            } finally {
                MDC.remove("requestId");
            }

            assertThat(seen.get()).isEqualTo("req-1");
        }
    }

    @Nested
    class 釣り場の情報を使わない {

        @Test
        void 引数の座標と地点コードだけで取得する() {
            weatherSucceeds();
            marineSucceeds();
            tideSucceeds();

            service().get(QUERY);

            assertThat(weatherFetcher.calls())
                    .extracting(FakeForecastFetcher.Call::location)
                    .containsOnly(NEAR_MERA);
            assertThat(marineFetcher.calls())
                    .extracting(FakeForecastFetcher.Call::location)
                    .containsOnly(NEAR_MERA);
            assertThat(tideFetcher.calls())
                    .extracting(FakeTideTableFetcher.Call::stationCode)
                    .containsOnly("MR");
        }

        @Test
        void 釣り場のモジュールの型に依存しない() {
            Stream<Class<?>> constructorTypes = Arrays.stream(MarineConditionsService.class.getConstructors())
                    .map(Constructor::getParameterTypes)
                    .flatMap(Arrays::stream);
            Stream<Class<?>> fieldTypes = Arrays.stream(MarineConditionsService.class.getDeclaredFields())
                    .map(Field::getType);

            assertThat(Stream.concat(constructorTypes, fieldTypes)
                            .map(Class::getPackageName)
                            .filter(Objects::nonNull))
                    .noneMatch(name -> name.startsWith("com.letsfishing.spots"));
        }
    }

    @Test
    void 出典の一覧は本機能が使い得るすべてのソースを返す() {
        List<?> attributions = service().attributions();

        assertThat(attributions).isEqualTo(SourceAttributions.ALL);
    }
}
