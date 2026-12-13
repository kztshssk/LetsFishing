package com.letsfishing.core.config;

import com.letsfishing.core.AppTime;
import com.letsfishing.core.web.NavigationItem;
import com.letsfishing.core.web.NavigationRegistry;
import java.time.Clock;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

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
}
