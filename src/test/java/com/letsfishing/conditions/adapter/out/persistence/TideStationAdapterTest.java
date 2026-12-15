package com.letsfishing.conditions.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import com.letsfishing.TestcontainersConfiguration;
import com.letsfishing.conditions.domain.TideStation;
import com.letsfishing.core.Coordinates;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * 観測地点マスタのアダプタを、Flyway で作った PostgreSQL 17（V3 の初期データ）に対して確かめる（要件 4.7）。
 *
 * <p>座標の期待値は、気象庁の「潮位表掲載地点一覧表（2026年）」（https://www.data.jma.go.jp/kaiyou/db/tide/suisan/station.php）の度・分を、手で度に換算したもの。
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({TestcontainersConfiguration.class, TideStationAdapter.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class TideStationAdapterTest {

    /** 2026 年版の掲載地点一覧表の地点数。 */
    private static final int STATIONS_IN_2026_LIST = 239;

    /** 換算の誤差の許容（度）。1e-9 度は約 0.1 mm。 */
    private static final double TOLERANCE = 1e-9;

    @Autowired
    TideStationAdapter adapter;

    @Autowired
    JdbcTemplate jdbcTemplate;

    @AfterEach
    void removeAddedStation() {
        jdbcTemplate.update("DELETE FROM tide_station WHERE code = '99'");
    }

    @Test
    void 全地点を一覧表の地点数だけ返す() {
        assertThat(adapter.findAll()).hasValueSatisfying(stations -> {
            assertThat(stations).hasSize(STATIONS_IN_2026_LIST);
            assertThat(stations).extracting(TideStation::code).doesNotHaveDuplicates();
        });
    }

    @Test
    void 稚内は45度24分と141度41分を度に換算して返す() {
        assertThat(adapter.findByCode("WN")).hasValueSatisfying(station -> {
            assertThat(station.name()).isEqualTo("稚内");
            assertThat(station.location().latitude()).isCloseTo(45.4, within(TOLERANCE));
            assertThat(station.location().longitude()).isCloseTo(141.0 + 41.0 / 60.0, within(TOLERANCE));
        });
    }

    @ParameterizedTest(name = "{0} {1}")
    @CsvSource({
        "WN, 稚内, 45.4, 141.683333333333",
        "KR, 釧路, 42.983333333333, 144.366666666667",
        "HK, 函館, 41.783333333333, 140.716666666667",
        "TK, 東京, 35.65, 139.766666666667",
        "QS, 横浜, 35.45, 139.65",
        "NH, 那覇, 26.216666666667, 127.666666666667",
        "IS, 石垣, 24.333333333333, 124.166666666667",
    })
    void 数件の地点の座標が一覧表と一致する(String code, String name, double latitude, double longitude) {
        assertThat(adapter.findByCode(code)).hasValueSatisfying(station -> {
            assertThat(station.code()).isEqualTo(code);
            assertThat(station.name()).isEqualTo(name);
            assertThat(station.location().latitude()).isCloseTo(latitude, within(TOLERANCE));
            assertThat(station.location().longitude()).isCloseTo(longitude, within(TOLERANCE));
        });
        assertThat(adapter.findAll())
                .hasValueSatisfying(stations -> assertThat(stations)
                        .filteredOn(station -> station.code().equals(code))
                        .singleElement()
                        .isEqualTo(adapter.findByCode(code).orElseThrow()));
    }

    @Test
    void マスタにない地点記号は空() {
        assertThat(adapter.findByCode("ZZ")).isEmpty();
    }

    @Test
    void 運用者が表に足した地点はプログラムを変えずにすぐ読める() {
        // 後片付けで消す地点記号が一覧表の地点でないこと
        assertThat(adapter.findByCode("99")).isEmpty();
        jdbcTemplate.update("INSERT INTO tide_station"
                + " (code, name, latitude_deg, latitude_min, longitude_deg, longitude_min, source_year)"
                + " VALUES ('99', '試験', 35, 0, 139, 30, 2027)");

        assertThat(adapter.findByCode("99")).contains(new TideStation("99", "試験", new Coordinates(35.0, 139.5)));
        assertThat(adapter.findAll())
                .hasValueSatisfying(stations -> assertThat(stations).hasSize(STATIONS_IN_2026_LIST + 1));
    }
}
