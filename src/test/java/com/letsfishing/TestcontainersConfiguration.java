package com.letsfishing;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * テスト用の PostgreSQL 17。compose.yaml と同じイメージを使い、接続先は {@link ServiceConnection} で自動で設定する。
 *
 * <p>アプリのコンテキストを起動するテストは、このクラスを {@code @Import} する。
 */
@TestConfiguration(proxyBeanMethods = false)
public class TestcontainersConfiguration {

    /** compose.yaml の services.postgres.image と揃える。 */
    static final DockerImageName POSTGRES_IMAGE = DockerImageName.parse("postgres:17.12");

    @Bean
    @ServiceConnection
    PostgreSQLContainer postgresContainer() {
        return new PostgreSQLContainer(POSTGRES_IMAGE);
    }
}
