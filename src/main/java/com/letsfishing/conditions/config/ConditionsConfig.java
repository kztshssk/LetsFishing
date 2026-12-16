package com.letsfishing.conditions.config;

import com.letsfishing.conditions.MarineConditionsUseCase;
import com.letsfishing.conditions.adapter.out.external.JmaTideTableClient;
import com.letsfishing.conditions.adapter.out.external.OpenMeteoMarineClient;
import com.letsfishing.conditions.adapter.out.external.OpenMeteoWeatherClient;
import com.letsfishing.conditions.application.CachedForecastSource;
import com.letsfishing.conditions.application.ConditionsSettings;
import com.letsfishing.conditions.application.ForecastCache;
import com.letsfishing.conditions.application.MarineConditionsService;
import com.letsfishing.conditions.application.MarineForecastFetcher;
import com.letsfishing.conditions.application.TideStationRepository;
import com.letsfishing.conditions.application.TideTableCache;
import com.letsfishing.conditions.application.TideTableFetcher;
import com.letsfishing.conditions.application.TideTableSource;
import com.letsfishing.conditions.application.WeatherForecastFetcher;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

/**
 * conditions の組み立て。設定（{@link ConditionsProperties}）を有効にし、ユースケースに渡す {@link ConditionsSettings} に変える。
 * 外部 API 用の {@link RestClient} に時間切れを付けて用意する（要件 8.3）。
 *
 * <p>ユースケースと取得の方針は素の Java なので、ここで Bean として生成し、出力 port に実装を結び付ける。外部 API のクライアントは
 * 接続先と時間切れを設定値から受け取るので、ここで生成する（要件 10.4）。永続化アダプタ（予報と潮位表のキャッシュ、観測地点マスタ）は
 * 自身が Bean になっているので、ここでは出力 port として受け取るだけにする。時計は core の {@link Clock} の Bean を使う。
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(ConditionsProperties.class)
public class ConditionsConfig {

    @Bean
    ConditionsSettings conditionsSettings(ConditionsProperties properties) {
        return properties.toSettings();
    }

    // --- ユースケースと取得の方針 ---

    /** 公開 API の入力 port（要件 1.1）。 */
    @Bean
    MarineConditionsUseCase marineConditionsUseCase(
            CachedForecastSource<WeatherSeries> weatherForecastSource,
            CachedForecastSource<MarineSeries> marineForecastSource,
            TideTableSource tideTableSource,
            ConditionsSettings settings,
            Clock clock) {
        return new MarineConditionsService(
                weatherForecastSource, marineForecastSource, tideTableSource, settings, clock);
    }

    /** 気象予報の取得の方針（保存期間内は保存結果を使う、要件 7.1）。 */
    @Bean
    CachedForecastSource<WeatherSeries> weatherForecastSource(
            WeatherForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock) {
        return CachedForecastSource.weather(fetcher, cache, settings, clock);
    }

    /** 海洋予報の取得の方針（保存期間内は保存結果を使う、要件 7.1）。 */
    @Bean
    CachedForecastSource<MarineSeries> marineForecastSource(
            MarineForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock) {
        return CachedForecastSource.marine(fetcher, cache, settings, clock);
    }

    /** 潮位表の取得の方針（年単位で保存結果を使う）。 */
    @Bean
    TideTableSource tideTableSource(
            TideTableFetcher fetcher,
            TideTableCache cache,
            TideStationRepository stations,
            ConditionsSettings settings,
            Clock clock) {
        return new TideTableSource(fetcher, cache, stations, settings, clock);
    }

    // --- 外部 API のクライアント（出力 port の実装） ---

    @Bean
    WeatherForecastFetcher weatherForecastFetcher(
            @Qualifier("conditionsRestClient") RestClient restClient, ConditionsProperties properties, Clock clock) {
        return new OpenMeteoWeatherClient(restClient, properties.weatherBaseUrl(), properties.httpTimeout(), clock);
    }

    @Bean
    MarineForecastFetcher marineForecastFetcher(
            @Qualifier("conditionsRestClient") RestClient restClient, ConditionsProperties properties, Clock clock) {
        return new OpenMeteoMarineClient(restClient, properties.marineBaseUrl(), properties.httpTimeout(), clock);
    }

    @Bean
    TideTableFetcher tideTableFetcher(
            @Qualifier("conditionsRestClient") RestClient restClient, ConditionsProperties properties, Clock clock) {
        return new JmaTideTableClient(restClient, properties.jmaBaseUrl(), properties.httpTimeout(), clock);
    }

    /** 3 つの外部 API（Open-Meteo の気象・海洋、気象庁）で共有する RestClient。接続先はクライアントごとに設定値から渡す。 */
    @Bean
    RestClient conditionsRestClient(ConditionsProperties properties) {
        return externalRestClient(properties.httpTimeout());
    }

    /**
     * 時間切れを付けた外部 API 用の RestClient を作る。
     *
     * <p>JDK の {@link HttpClient} の接続の時間切れと、Spring の {@link JdkClientHttpRequestFactory} の読み取りの時間切れに同じ値を設定する。
     * Spring 7 の読み取りの時間切れは、要求の送信の開始から 1 つのタイマーで数え、応答の開始までに過ぎれば要求を取り消し
     * （{@code HttpTimeoutException}）、本文の受け取りの途中で過ぎれば本文のストリームを閉じる。接続もこのタイマーの内に入るので、
     * 接続と読み取りの時間切れは積み重ならず、1 回の要求は本文の受け取りまで含めて {@code timeout} で打ち切られる（research.md）。
     *
     * @param timeout 接続と読み取りの時間切れ
     * @return 外部 API 用の RestClient
     */
    static RestClient externalRestClient(Duration timeout) {
        HttpClient httpClient = HttpClient.newBuilder().connectTimeout(timeout).build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(timeout);
        return RestClient.builder().requestFactory(requestFactory).build();
    }
}
