package com.letsfishing.conditions.config;

import com.letsfishing.conditions.application.ConditionsSettings;
import java.net.http.HttpClient;
import java.time.Duration;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

/**
 * conditions の組み立て。設定（{@link ConditionsProperties}）を有効にし、ユースケースに渡す {@link ConditionsSettings} に変える。
 * 外部 API 用の {@link RestClient} に時間切れを付けて用意する（要件 8.3）。
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(ConditionsProperties.class)
public class ConditionsConfig {

    @Bean
    ConditionsSettings conditionsSettings(ConditionsProperties properties) {
        return properties.toSettings();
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
