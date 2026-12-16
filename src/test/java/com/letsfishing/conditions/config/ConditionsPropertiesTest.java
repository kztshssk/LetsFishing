package com.letsfishing.conditions.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import com.letsfishing.conditions.application.ConditionsSettings;
import com.letsfishing.conditions.application.ForecastCache;
import com.letsfishing.conditions.application.TideStationRepository;
import com.letsfishing.conditions.application.TideTableCache;
import java.time.Clock;
import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.context.properties.bind.validation.BindValidationException;
import org.springframework.boot.test.context.ConfigDataApplicationContextInitializer;
import org.springframework.boot.test.context.assertj.AssertableApplicationContext;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

/** {@code letsfishing.conditions.*} の既定値と起動時の検証（要件 7.2、8.3、10.4）。DB は使わない。 */
class ConditionsPropertiesTest {

    /** 永続化アダプタ（出力 port）と時計は別のモジュール・アダプタの Bean なので、ここでは代わりを置く。 */
    private final ApplicationContextRunner runner = new ApplicationContextRunner()
            .withUserConfiguration(ConditionsConfig.class)
            .withBean(Clock.class, Clock::systemUTC)
            .withBean(ForecastCache.class, () -> mock(ForecastCache.class))
            .withBean(TideTableCache.class, () -> mock(TideTableCache.class))
            .withBean(TideStationRepository.class, () -> mock(TideStationRepository.class));

    @Test
    void 設定がなくても既定値で起動する() {
        runner.run(context -> {
            assertThat(context).hasNotFailed();
            assertDefaults(context.getBean(ConditionsProperties.class));
        });
    }

    @Test
    void application_ymlの既定値はdesignの表と一致する() {
        runner.withInitializer(new ConfigDataApplicationContextInitializer()).run(context -> {
            assertThat(context).hasNotFailed();
            assertDefaults(context.getBean(ConditionsProperties.class));
        });
    }

    @Test
    void ユースケースに渡す設定値に変える() {
        runner.withPropertyValues(
                        "letsfishing.conditions.forecast-ttl=3h",
                        "letsfishing.conditions.stale-allowance=6h",
                        "letsfishing.conditions.failure-backoff=1m",
                        "letsfishing.conditions.tide-not-found-ttl=12h",
                        "letsfishing.conditions.wave-grid-warning-distance-km=7.5",
                        "letsfishing.conditions.station-max-distance-km=30")
                .run(context -> assertThat(context.getBean(ConditionsSettings.class))
                        .isEqualTo(new ConditionsSettings(
                                Duration.ofHours(3),
                                Duration.ofHours(6),
                                Duration.ofMinutes(1),
                                Duration.ofHours(12),
                                7.5,
                                30.0)));
    }

    @ParameterizedTest
    @ValueSource(strings = {"1h", "3h"})
    void 保存期間は1時間以上3時間以下なら起動する(String ttl) {
        runner.withPropertyValues("letsfishing.conditions.forecast-ttl=" + ttl)
                .run(context -> assertThat(context).hasNotFailed());
    }

    @ParameterizedTest
    @ValueSource(strings = {"59m", "181m", "0s", "-2h"})
    void 保存期間が1時間から3時間の外なら起動しない(String ttl) {
        runner.withPropertyValues("letsfishing.conditions.forecast-ttl=" + ttl)
                .run(context -> assertFailsValidation(context));
    }

    @ParameterizedTest
    @ValueSource(strings = {"2h", "1h"})
    void 許容期間が保存期間以下なら起動しない(String staleAllowance) {
        runner.withPropertyValues("letsfishing.conditions.stale-allowance=" + staleAllowance)
                .run(context -> assertFailsValidation(context));
    }

    @Test
    void 許容期間が保存期間より長ければ起動する() {
        runner.withPropertyValues("letsfishing.conditions.stale-allowance=121m")
                .run(context -> assertThat(context).hasNotFailed());
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "letsfishing.conditions.failure-backoff=0s",
                "letsfishing.conditions.failure-backoff=-5m",
                "letsfishing.conditions.tide-not-found-ttl=0s",
                "letsfishing.conditions.http-timeout=0s",
                "letsfishing.conditions.http-timeout=-1s",
                "letsfishing.conditions.wave-grid-warning-distance-km=0",
                "letsfishing.conditions.wave-grid-warning-distance-km=-1",
                "letsfishing.conditions.station-max-distance-km=0",
                "letsfishing.conditions.station-max-distance-km=-50"
            })
    void 正であるべき値が0以下なら起動しない(String property) {
        runner.withPropertyValues(property).run(context -> assertFailsValidation(context));
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "letsfishing.conditions.weather-base-url=",
                "letsfishing.conditions.weather-base-url=api.open-meteo.com",
                "letsfishing.conditions.marine-base-url=not a url",
                "letsfishing.conditions.marine-base-url=ftp://marine-api.open-meteo.com",
                "letsfishing.conditions.jma-base-url=//www.data.jma.go.jp",
                "letsfishing.conditions.jma-base-url= "
            })
    void 接続先がhttpかhttpsのURLでなければ起動しない(String property) {
        runner.withPropertyValues(property).run(context -> assertFailsValidation(context));
    }

    @Test
    void 接続先をテスト用のURLに差し替えられる() {
        runner.withPropertyValues(
                        "letsfishing.conditions.weather-base-url=http://localhost:8089",
                        "letsfishing.conditions.marine-base-url=http://127.0.0.1:9000",
                        "letsfishing.conditions.jma-base-url=https://jma.example.test")
                .run(context -> {
                    ConditionsProperties properties = context.getBean(ConditionsProperties.class);
                    assertThat(properties.weatherBaseUrl()).isEqualTo("http://localhost:8089");
                    assertThat(properties.marineBaseUrl()).isEqualTo("http://127.0.0.1:9000");
                    assertThat(properties.jmaBaseUrl()).isEqualTo("https://jma.example.test");
                });
    }

    /** 起動が、設定の検証の誤り（ほかの原因ではなく）で失敗したことを確かめる。 */
    private static void assertFailsValidation(AssertableApplicationContext context) {
        assertThat(context).hasFailed();
        assertThat(context.getStartupFailure()).rootCause().isInstanceOf(BindValidationException.class);
    }

    private static void assertDefaults(ConditionsProperties properties) {
        assertThat(properties.forecastTtl()).isEqualTo(Duration.ofHours(2));
        assertThat(properties.staleAllowance()).isEqualTo(Duration.ofHours(12));
        assertThat(properties.failureBackoff()).isEqualTo(Duration.ofMinutes(5));
        assertThat(properties.tideNotFoundTtl()).isEqualTo(Duration.ofHours(24));
        assertThat(properties.waveGridWarningDistanceKm()).isEqualTo(5.0);
        assertThat(properties.stationMaxDistanceKm()).isEqualTo(50.0);
        assertThat(properties.httpTimeout()).isEqualTo(Duration.ofSeconds(10));
        assertThat(properties.weatherBaseUrl()).isEqualTo("https://api.open-meteo.com");
        assertThat(properties.marineBaseUrl()).isEqualTo("https://marine-api.open-meteo.com");
        assertThat(properties.jmaBaseUrl()).isEqualTo("https://www.data.jma.go.jp");
    }
}
