package com.letsfishing.core.config;

import com.letsfishing.core.AppTime;
import java.time.Clock;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 全モジュールで共有する Bean。 */
@Configuration(proxyBeanMethods = false)
public class CoreConfig {

    /** 現在時刻の取得元。テストで差し替えられるよう、{@code now()} を直接呼ばずにこれを注入して使う。 */
    @Bean
    Clock clock() {
        return Clock.system(AppTime.ZONE);
    }
}
