package com.letsfishing.spots.config;

import com.letsfishing.core.web.NavigationItem;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.application.FindSpotsService;
import com.letsfishing.spots.application.ManageSpotsService;
import com.letsfishing.spots.application.SpotRepository;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * spots の組み立て。ユースケースの実装は素の Java なので、ここで Bean として生成し、出力 port の実装（永続化アダプタ）を結び付ける。
 *
 * <p>永続化アダプタは自身が Bean になっているので、ここでは {@link SpotRepository} を受け取るだけにする。共通ヘッダーのナビゲーションに「釣り場」も登録する。
 */
@Configuration(proxyBeanMethods = false)
public class SpotsConfig {

    @Bean
    FindSpotsUseCase findSpotsUseCase(SpotRepository repository) {
        return new FindSpotsService(repository);
    }

    @Bean
    ManageSpotsUseCase manageSpotsUseCase(SpotRepository repository) {
        return new ManageSpotsService(repository);
    }

    /** 共通ヘッダーのナビゲーションの「釣り場」（要件 8.1）。core の NavigationRegistry が集めて並べる。 */
    @Bean
    NavigationItem spotsNavigationItem() {
        return new NavigationItem("釣り場", "/spots", 10);
    }
}
