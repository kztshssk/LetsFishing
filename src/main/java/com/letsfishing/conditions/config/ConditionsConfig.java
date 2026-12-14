package com.letsfishing.conditions.config;

import com.letsfishing.conditions.application.ConditionsSettings;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * conditions の組み立て。設定（{@link ConditionsProperties}）を有効にし、ユースケースに渡す {@link ConditionsSettings} に変える。
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(ConditionsProperties.class)
public class ConditionsConfig {

    @Bean
    ConditionsSettings conditionsSettings(ConditionsProperties properties) {
        return properties.toSettings();
    }
}
