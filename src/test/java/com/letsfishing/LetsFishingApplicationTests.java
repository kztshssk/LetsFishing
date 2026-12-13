package com.letsfishing;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;

/** 空の DB でアプリ全体が起動し、Flyway が保存領域を用意することを確かめる（要件 8.5）。 */
@SpringBootTest
@Import(TestcontainersConfiguration.class)
class LetsFishingApplicationTests {

    @Autowired
    JdbcTemplate jdbcTemplate;

    @Test
    void 空のDBで起動するとspotテーブルが用意され釣り場0件で始まる() {
        Integer tables = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'spot'",
                Integer.class);
        assertThat(tables).isEqualTo(1);

        Integer spots = jdbcTemplate.queryForObject("SELECT count(*) FROM spot", Integer.class);
        assertThat(spots).isZero();
    }
}
