package com.letsfishing.conditions.application;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.ForecastWindow;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.SourcedSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.List;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/**
 * 予報の取得の方針（design「予報の取得の方針（CachedForecastSource）」、要件 7.1、7.2、7.3、7.6、8.1）。
 *
 * <p>フェイクの取得は、結果を積んでいないのに呼ばれると例外を投げる。「取得しない」場面では結果を積まないことで、取得しなかったことを確かめる。
 */
class CachedForecastSourceTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Coordinates MERA = new Coordinates(34.92, 139.83);
    private static final ForecastKey KEY = ForecastKey.of(MERA);
    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final LocalDate YESTERDAY = TODAY.minusDays(1);
    private static final ZonedDateTime NOW = TODAY.atTime(9, 0).atZone(TOKYO);

    /** 保存期間 2 時間、許容期間 12 時間、控える期間 5 分（既定値）。 */
    private static final ConditionsSettings SETTINGS = new ConditionsSettings(
            Duration.ofHours(2), Duration.ofHours(12), Duration.ofMinutes(5), Duration.ofHours(24), 5, 50);

    private static final WeatherSeries OLD_WEATHER = new WeatherSeries(List.of(hour(YESTERDAY, 1.0)));
    private static final WeatherSeries NEW_WEATHER = new WeatherSeries(List.of(hour(TODAY, 2.0)));

    private final InMemoryForecastCache cache = new InMemoryForecastCache();
    private final FakeWeatherForecastFetcher weatherFetcher = new FakeWeatherForecastFetcher();
    private final FakeMarineForecastFetcher marineFetcher = new FakeMarineForecastFetcher();

    private static WeatherSeries.Hour hour(LocalDate date, double windSpeed) {
        return new WeatherSeries.Hour(date.atTime(0, 0), windSpeed, null, null, null, null);
    }

    private CachedForecastSource<WeatherSeries> weatherAt(ZonedDateTime now) {
        return CachedForecastSource.weather(weatherFetcher, cache, SETTINGS, Clock.fixed(now.toInstant(), TOKYO));
    }

    private static ForecastWindow todayWindow() {
        return ForecastWindow.startingOn(MERA, TODAY);
    }

    /** 今日〜3 日後を要求する。 */
    private SourcedSeries<WeatherSeries> getWholeWindow(ZonedDateTime now) {
        return weatherAt(now).get(todayWindow(), TODAY, TODAY.plusDays(3));
    }

    private static FetchResult<WeatherSeries> fetched(WeatherSeries series, ZonedDateTime fetchedAt) {
        return new FetchResult.Fetched<>(series, fetchedAt);
    }

    private static FetchResult<WeatherSeries> failed(SourceProblem reason) {
        return new FetchResult.Failed<>(reason, null);
    }

    private CachedForecast<WeatherSeries> stored() {
        return cache.findWeather(KEY).orElseThrow();
    }

    @Nested
    class 保存期間内の保存結果 {

        @Test
        void 保存期間内で要求の期間を含めば取得せずに保存結果を使う() {
            ZonedDateTime savedAt = NOW.minusMinutes(119);
            cache.saveWeather(KEY, OLD_WEATHER, TODAY, savedAt);

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(weatherFetcher.calls()).isEmpty();
            assertThat(result.series()).isEqualTo(OLD_WEATHER);
            assertThat(result.status()).isEqualTo(new SourceStatus(SourceState.OK, savedAt, false, null));
        }

        @Test
        void 前日に保存した窓でも要求の期間を含み保存期間内なら取得しない() {
            ZonedDateTime savedAt = TODAY.atTime(0, 0).atZone(TOKYO).minusMinutes(30);
            cache.saveWeather(KEY, OLD_WEATHER, YESTERDAY, savedAt);

            SourcedSeries<WeatherSeries> result =
                    weatherAt(savedAt.plusHours(1)).get(todayWindow(), TODAY, TODAY.plusDays(2));

            assertThat(weatherFetcher.calls()).isEmpty();
            assertThat(result.status()).isEqualTo(new SourceStatus(SourceState.OK, savedAt, false, null));
        }

        @Test
        void 保存期間内でも要求の期間を含まなければ取り直す() {
            ZonedDateTime savedAt = NOW.minusMinutes(10);
            cache.saveWeather(KEY, OLD_WEATHER, YESTERDAY, savedAt);
            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(result.series()).isEqualTo(NEW_WEATHER);
        }
    }

    @Nested
    class 外部からの取得 {

        @Test
        void 保存結果がなければ今日から3日後までの窓で取得して保存する() {
            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW));

            SourcedSeries<WeatherSeries> result =
                    weatherAt(NOW).get(todayWindow(), TODAY.plusDays(1), TODAY.plusDays(1));

            assertThat(weatherFetcher.calls())
                    .containsExactly(new FakeForecastFetcher.Call(MERA, TODAY, TODAY.plusDays(3)));
            assertThat(result.series()).isEqualTo(NEW_WEATHER);
            assertThat(result.status()).isEqualTo(new SourceStatus(SourceState.OK, NOW, false, null));
            assertThat(stored().saved()).isEqualTo(new CachedForecast.Saved<>(NEW_WEATHER, TODAY, NOW));
        }

        @Test
        void 保存期間を過ぎたら取り直して上書きする() {
            cache.saveWeather(KEY, OLD_WEATHER, TODAY, NOW.minusHours(2));
            ZonedDateTime fetchedAt = NOW.plusSeconds(1);
            weatherFetcher.willReturn(fetched(NEW_WEATHER, fetchedAt));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(result.series()).isEqualTo(NEW_WEATHER);
            assertThat(result.status()).isEqualTo(new SourceStatus(SourceState.OK, fetchedAt, false, null));
            assertThat(stored().saved()).isEqualTo(new CachedForecast.Saved<>(NEW_WEATHER, TODAY, fetchedAt));
        }

        @Test
        void 取り直した後は保存結果から返す() {
            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW));
            getWholeWindow(NOW);

            SourcedSeries<WeatherSeries> second = getWholeWindow(NOW.plusMinutes(30));

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(second.series()).isEqualTo(NEW_WEATHER);
        }

        @Test
        void キャッシュを読めなくても取得した値で返す() {
            cache.failing();
            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(result.series()).isEqualTo(NEW_WEATHER);
            assertThat(result.status().state()).isEqualTo(SourceState.OK);
        }
    }

    @Nested
    class 取得の失敗 {

        @Test
        void 失敗したら許容期間内の古い保存結果をstaleで返し失敗を記録する() {
            ZonedDateTime savedAt = NOW.minusHours(11);
            cache.saveWeather(KEY, OLD_WEATHER, TODAY, savedAt);
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(result.series()).isEqualTo(OLD_WEATHER);
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.OK, savedAt, true, SourceProblem.TIMEOUT));
            assertThat(stored().lastFailedAt()).isEqualTo(NOW);
            assertThat(stored().retryNotBefore()).isEqualTo(NOW.plusMinutes(5));
            assertThat(stored().saved()).isNotNull();
        }

        @Test
        void 許容期間を過ぎた保存結果しかなければ欠損になる() {
            cache.saveWeather(KEY, OLD_WEATHER, TODAY, NOW.minusHours(12));
            weatherFetcher.willReturn(failed(SourceProblem.UPSTREAM_ERROR));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(result.series()).isNull();
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.UPSTREAM_ERROR));
        }

        @Test
        void 保存結果がなければ欠損になる() {
            weatherFetcher.willReturn(failed(SourceProblem.MALFORMED_RESPONSE));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(result.series()).isNull();
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.MALFORMED_RESPONSE));
            assertThat(stored().lastFailedAt()).isEqualTo(NOW);
        }

        @Test
        void 古い保存結果が要求の期間の一部しか含まなくても含まれる日の値を使う() {
            ZonedDateTime savedAt = NOW.minusHours(3);
            cache.saveWeather(KEY, OLD_WEATHER, YESTERDAY, savedAt);
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(result.series()).isEqualTo(OLD_WEATHER);
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.OK, savedAt, true, SourceProblem.TIMEOUT));
        }

        @Test
        void 保存期間内でも期間の一部しか含まない保存結果はstaleとして返す() {
            ZonedDateTime savedAt = NOW.minusMinutes(10);
            cache.saveWeather(KEY, OLD_WEATHER, YESTERDAY, savedAt);
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(result.series()).isEqualTo(OLD_WEATHER);
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.OK, savedAt, true, SourceProblem.TIMEOUT));
        }

        @Test
        void 古い保存結果が要求の期間を1日も含まなければ欠損になる() {
            cache.saveWeather(KEY, OLD_WEATHER, YESTERDAY, NOW.minusHours(3));
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));

            SourcedSeries<WeatherSeries> result =
                    weatherAt(NOW).get(todayWindow(), TODAY.plusDays(3), TODAY.plusDays(3));

            assertThat(result.series()).isNull();
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.TIMEOUT));
        }
    }

    @Nested
    class 控える期間 {

        @Test
        void 失敗の直後は取得せず許容期間内の古い保存結果を返す() {
            ZonedDateTime savedAt = NOW.minusHours(3);
            cache.saveWeather(KEY, OLD_WEATHER, TODAY, savedAt);
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));
            getWholeWindow(NOW);

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW.plusMinutes(4));

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(result.series()).isEqualTo(OLD_WEATHER);
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.OK, savedAt, true, SourceProblem.BACKING_OFF));
        }

        @Test
        void 失敗の直後で保存結果がなければ取得せず欠損になる() {
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT));
            getWholeWindow(NOW);

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW.plusMinutes(4));

            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(result.series()).isNull();
            assertThat(result.status())
                    .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.BACKING_OFF));
        }

        @Test
        void 控える期間を過ぎたら取り直す() {
            weatherFetcher.willReturn(failed(SourceProblem.TIMEOUT), fetched(NEW_WEATHER, NOW.plusMinutes(5)));
            getWholeWindow(NOW);

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW.plusMinutes(5));

            assertThat(weatherFetcher.calls()).hasSize(2);
            assertThat(result.series()).isEqualTo(NEW_WEATHER);
        }

        @Test
        void 次に問い合わせてよい時刻の記録がなくても最後の失敗から控える期間は取得しない() {
            cache.recordFailure(ForecastKind.WEATHER, KEY, NOW.minusMinutes(1), null);

            SourcedSeries<WeatherSeries> result = getWholeWindow(NOW);

            assertThat(weatherFetcher.calls()).isEmpty();
            assertThat(result.status().problem()).isEqualTo(SourceProblem.BACKING_OFF);
        }

        @Test
        void 利用上限のRetryAfterが控える期間より長ければそれを控える期間にする() {
            weatherFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.RATE_LIMITED, Duration.ofMinutes(30)));

            SourcedSeries<WeatherSeries> first = getWholeWindow(NOW);
            SourcedSeries<WeatherSeries> during = getWholeWindow(NOW.plusMinutes(29));

            assertThat(first.status())
                    .isEqualTo(new SourceStatus(SourceState.MISSING, null, false, SourceProblem.RATE_LIMITED));
            assertThat(stored().retryNotBefore()).isEqualTo(NOW.plusMinutes(30));
            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(during.status().problem()).isEqualTo(SourceProblem.BACKING_OFF);

            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW.plusMinutes(30)));
            SourcedSeries<WeatherSeries> after = getWholeWindow(NOW.plusMinutes(30));
            assertThat(weatherFetcher.calls()).hasSize(2);
            assertThat(after.series()).isEqualTo(NEW_WEATHER);
        }

        @Test
        void RetryAfterが控える期間より短ければ控える期間を使う() {
            weatherFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.RATE_LIMITED, Duration.ofSeconds(10)));

            getWholeWindow(NOW);

            assertThat(stored().retryNotBefore()).isEqualTo(NOW.plusMinutes(5));
        }
    }

    @Nested
    class 海洋予報 {

        private static final MarineSeries MARINE = new MarineSeries(new Coordinates(34.9, 139.8), List.of());

        private CachedForecastSource<MarineSeries> marineAt(ZonedDateTime now) {
            return CachedForecastSource.marine(marineFetcher, cache, SETTINGS, Clock.fixed(now.toInstant(), TOKYO));
        }

        @Test
        void 海洋予報も同じ方針で保存結果を使い気象とは別に保存する() {
            marineFetcher.willReturn(new FetchResult.Fetched<>(MARINE, NOW));

            SourcedSeries<MarineSeries> first = marineAt(NOW).get(todayWindow(), TODAY, TODAY.plusDays(3));
            SourcedSeries<MarineSeries> second =
                    marineAt(NOW.plusMinutes(30)).get(todayWindow(), TODAY, TODAY.plusDays(3));

            assertThat(marineFetcher.calls()).hasSize(1);
            assertThat(first.series()).isEqualTo(MARINE);
            assertThat(second.status()).isEqualTo(new SourceStatus(SourceState.OK, NOW, false, null));
            assertThat(cache.findMarine(KEY).orElseThrow().saved())
                    .isEqualTo(new CachedForecast.Saved<>(MARINE, TODAY, NOW));
            assertThat(cache.findWeather(KEY)).isEmpty();
        }

        @Test
        void 海洋予報の失敗は海洋の種類で記録し気象の取得を控えない() {
            marineFetcher.willReturn(new FetchResult.Failed<>(SourceProblem.TIMEOUT, null));
            marineAt(NOW).get(todayWindow(), TODAY, TODAY.plusDays(3));
            weatherFetcher.willReturn(fetched(NEW_WEATHER, NOW));

            SourcedSeries<WeatherSeries> weather = getWholeWindow(NOW.plusMinutes(1));

            assertThat(cache.findMarine(KEY).orElseThrow().lastFailedAt()).isEqualTo(NOW);
            assertThat(weatherFetcher.calls()).hasSize(1);
            assertThat(weather.series()).isEqualTo(NEW_WEATHER);
        }
    }
}
