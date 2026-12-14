package com.letsfishing.core.config;

import com.letsfishing.core.AppTime;
import com.letsfishing.core.web.NavigationItem;
import com.letsfishing.core.web.NavigationRegistry;
import com.letsfishing.core.web.RequestIdFilter;
import jakarta.servlet.DispatcherType;
import java.time.Clock;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.Ordered;

/** 全モジュールで共有する Bean。 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(LetsFishingWebProperties.class)
public class CoreConfig {

    /** 現在時刻の取得元。テストで差し替えられるよう、{@code now()} を直接呼ばずにこれを注入して使う。 */
    @Bean
    Clock clock() {
        return Clock.system(AppTime.ZONE);
    }

    /**
     * 各モジュールが登録した {@link NavigationItem} の Bean を集める。共通レイアウトが Bean 名 {@code navigationRegistry} で参照する。
     * 項目が1つもなくても作る。
     */
    @Bean
    NavigationRegistry navigationRegistry(ObjectProvider<NavigationItem> items) {
        return new NavigationRegistry(items.orderedStream().toList());
    }

    /**
     * 要求 ID のフィルタ。ほかのフィルタのログにも要求 ID が付くよう、高い優先度で登録する。エラーの転送（存在しない画面など）でも働かせる。
     */
    @Bean
    FilterRegistrationBean<RequestIdFilter> requestIdFilter() {
        FilterRegistrationBean<RequestIdFilter> registration = new FilterRegistrationBean<>(new RequestIdFilter());
        registration.setOrder(Ordered.HIGHEST_PRECEDENCE + 1);
        registration.setDispatcherTypes(DispatcherType.REQUEST, DispatcherType.ERROR);
        return registration;
    }
}
