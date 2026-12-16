package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.TestcontainersConfiguration;
import com.letsfishing.conditions.application.CachedForecast;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.AppTime;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * 予報のキャッシュのアダプタを、Flyway で作った PostgreSQL 17 に対して確かめる（要件 7.1、7.7）。
 *
 * <p>本番と同じく、アダプタの呼び出しごとに別のトランザクションで動かすため、テストのトランザクションは使わない。
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfiguration.class, ForecastCacheAdapter.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class ForecastCacheAdapterTest {

    private static final ForecastKey KEY = new ForecastKey(new BigDecimal("35.13"), new BigDecimal("139.61"));
    private static final ForecastKey OTHER_KEY = new ForecastKey(new BigDecimal("35.14"), new BigDecimal("139.61"));
    private static final LocalDate WINDOW_START = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime FETCHED_AT = ZonedDateTime.of(2026, 12, 15, 9, 30, 15, 0, AppTime.ZONE);

    @Autowired
    ForecastCacheAdapter adapter;

    @Autowired
    JdbcTemplate jdbcTemplate;

    @BeforeEach
    void clean() {
        jdbcTemplate.update("DELETE FROM forecast_cache");
    }

    @Test
    void 記録がなければ空() {
        assertThat(adapter.findWeather(KEY)).isEmpty();
        assertThat(adapter.findMarine(KEY)).isEmpty();
    }

    @Test
    void 気象予報を保存すると同じ系列と初日と取得時刻で読み出せる() {
        WeatherSeries series = SeriesJsonTest.weatherSeries();

        adapter.saveWeather(KEY, series, WINDOW_START, FETCHED_AT);

        assertThat(adapter.findWeather(KEY))
                .contains(
                        new CachedForecast<>(new CachedForecast.Saved<>(series, WINDOW_START, FETCHED_AT), null, null));
    }

    @Test
    void 海洋予報を保存すると格子点と値なしを含めて同じ系列で読み出せる() {
        MarineSeries series = SeriesJsonTest.marineSeries();

        adapter.saveMarine(KEY, series, WINDOW_START, FETCHED_AT);

        assertThat(adapter.findMarine(KEY))
                .contains(
                        new CachedForecast<>(new CachedForecast.Saved<>(series, WINDOW_START, FETCHED_AT), null, null));
    }

    @Test
    void 系列はJSONの文字列としてキーの行に保存される() {
        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);

        String payload = jdbcTemplate.queryForObject(
                "SELECT payload FROM forecast_cache WHERE kind = 'WEATHER' AND lat_key = 35.13 AND lon_key = 139.61",
                String.class);
        assertThat(payload).isEqualTo(SeriesJson.write(SeriesJsonTest.weatherSeries()));
    }

    @Test
    void 気象と海洋は同じキーでも別に保存される() {
        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);

        assertThat(adapter.findMarine(KEY)).isEmpty();

        adapter.saveMarine(KEY, SeriesJsonTest.marineSeries(), WINDOW_START.plusDays(1), FETCHED_AT.plusHours(1));

        assertThat(adapter.findWeather(KEY))
                .hasValueSatisfying(cached -> assertThat(cached.saved())
                        .isEqualTo(
                                new CachedForecast.Saved<>(SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT)));
        assertThat(adapter.findMarine(KEY))
                .hasValueSatisfying(cached -> assertThat(cached.saved())
                        .isEqualTo(new CachedForecast.Saved<>(
                                SeriesJsonTest.marineSeries(), WINDOW_START.plusDays(1), FETCHED_AT.plusHours(1))));
    }

    @Test
    void 座標のキーが違えば別に保存される() {
        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);

        assertThat(adapter.findWeather(OTHER_KEY)).isEmpty();
    }

    @Test
    void 同じキーに保存し直すと上書きされる() {
        WeatherSeries newer = new WeatherSeries(
                List.of(new WeatherSeries.Hour(LocalDateTime.of(2026, 12, 16, 0, 0), 1.0, 2.0, 3.0, 4.0, 5)));

        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);
        adapter.saveWeather(KEY, newer, WINDOW_START.plusDays(1), FETCHED_AT.plusDays(1));

        assertThat(adapter.findWeather(KEY))
                .contains(new CachedForecast<>(
                        new CachedForecast.Saved<>(newer, WINDOW_START.plusDays(1), FETCHED_AT.plusDays(1)),
                        null,
                        null));
        assertThat(jdbcTemplate.queryForObject("SELECT count(*) FROM forecast_cache", Integer.class))
                .isEqualTo(1);
    }

    @Test
    void 失敗だけを記録すると保存結果なしで失敗の時刻と次に問い合わせてよい時刻を返す() {
        ZonedDateTime failedAt = FETCHED_AT.plusHours(3);
        ZonedDateTime retryNotBefore = failedAt.plusMinutes(5);

        adapter.recordFailure(ForecastKind.MARINE, KEY, failedAt, retryNotBefore);

        assertThat(adapter.findMarine(KEY)).contains(new CachedForecast<>(null, failedAt, retryNotBefore));
        assertThat(adapter.findWeather(KEY)).isEmpty();
    }

    @Test
    void 次に問い合わせてよい時刻がない失敗も記録できる() {
        adapter.recordFailure(ForecastKind.WEATHER, KEY, FETCHED_AT, null);

        assertThat(adapter.findWeather(KEY)).contains(new CachedForecast<>(null, FETCHED_AT, null));
    }

    @Test
    void 失敗の記録は保存結果を消さない() {
        WeatherSeries series = SeriesJsonTest.weatherSeries();
        ZonedDateTime failedAt = FETCHED_AT.plusHours(3);
        ZonedDateTime retryNotBefore = failedAt.plusMinutes(10);

        adapter.saveWeather(KEY, series, WINDOW_START, FETCHED_AT);
        adapter.recordFailure(ForecastKind.WEATHER, KEY, failedAt, retryNotBefore);

        assertThat(adapter.findWeather(KEY))
                .contains(new CachedForecast<>(
                        new CachedForecast.Saved<>(series, WINDOW_START, FETCHED_AT), failedAt, retryNotBefore));
    }

    @Test
    void 保存は失敗の記録を消さない() {
        MarineSeries series = SeriesJsonTest.marineSeries();
        ZonedDateTime failedAt = FETCHED_AT.minusHours(1);
        ZonedDateTime retryNotBefore = failedAt.plusMinutes(5);

        adapter.recordFailure(ForecastKind.MARINE, KEY, failedAt, retryNotBefore);
        adapter.saveMarine(KEY, series, WINDOW_START, FETCHED_AT);

        assertThat(adapter.findMarine(KEY))
                .contains(new CachedForecast<>(
                        new CachedForecast.Saved<>(series, WINDOW_START, FETCHED_AT), failedAt, retryNotBefore));
    }

    @Test
    void 失敗を記録し直すと失敗の時刻と次に問い合わせてよい時刻を上書きする() {
        adapter.recordFailure(ForecastKind.WEATHER, KEY, FETCHED_AT, FETCHED_AT.plusMinutes(30));
        adapter.recordFailure(ForecastKind.WEATHER, KEY, FETCHED_AT.plusHours(1), null);

        assertThat(adapter.findWeather(KEY)).contains(new CachedForecast<>(null, FETCHED_AT.plusHours(1), null));
    }

    @Test
    void 時刻はAsia_Tokyoで同じ瞬間として返す() {
        ZonedDateTime fetchedAtUtc = FETCHED_AT.withZoneSameInstant(ZoneOffset.UTC);

        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, fetchedAtUtc);

        assertThat(adapter.findWeather(KEY)).hasValueSatisfying(cached -> {
            CachedForecast.Saved<WeatherSeries> saved = cached.saved();
            assertThat(saved).isNotNull();
            assertThat(saved.fetchedAt()).isEqualTo(FETCHED_AT);
            assertThat(saved.fetchedAt().getZone()).isEqualTo(AppTime.ZONE);
        });
    }

    @Test
    void 読めないJSONは保存結果なしとして扱い失敗の記録は返す() {
        ZonedDateTime failedAt = FETCHED_AT.plusHours(1);
        adapter.saveWeather(KEY, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);
        adapter.recordFailure(ForecastKind.WEATHER, KEY, failedAt, null);
        jdbcTemplate.update("UPDATE forecast_cache SET payload = '{\"version\":2}' WHERE kind = 'WEATHER'");

        assertThat(adapter.findWeather(KEY)).contains(new CachedForecast<>(null, failedAt, null));
    }

    @Test
    void 読めないJSONだけの行は記録なしとして扱う() {
        adapter.saveMarine(KEY, SeriesJsonTest.marineSeries(), WINDOW_START, FETCHED_AT);
        jdbcTemplate.update("UPDATE forecast_cache SET payload = 'broken' WHERE kind = 'MARINE'");

        assertThat(adapter.findMarine(KEY)).isEmpty();
    }

    @Test
    void 負の座標のキーも保存して読み出せる() {
        ForecastKey southWest = new ForecastKey(new BigDecimal("-33.87"), new BigDecimal("-151.21"));

        adapter.saveWeather(southWest, SeriesJsonTest.weatherSeries(), WINDOW_START, FETCHED_AT);

        assertThat(adapter.findWeather(southWest)).isPresent();
        assertThat(adapter.findWeather(KEY)).isEmpty();
    }
}
