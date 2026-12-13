package com.letsfishing.spots.config;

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
 * <p>永続化アダプタは自身が Bean になっているので、ここでは {@link SpotRepository} を受け取るだけにする。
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
}
