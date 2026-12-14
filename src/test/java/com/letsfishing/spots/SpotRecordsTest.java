package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.Coordinates;
import org.junit.jupiter.api.Test;

class SpotRecordsTest {

    private static final Coordinates LOCATION = new Coordinates(35.13, 139.62);

    @Test
    void 読み取り結果はメモと観測地点コードがなければnullで表す() {
        SpotId id = SpotId.generate();

        SpotView view = new SpotView(id, "城ヶ島", LOCATION, SpotType.ROCKY, 180, null, true, null);

        assertThat(view.id()).isEqualTo(id);
        assertThat(view.name()).isEqualTo("城ヶ島");
        assertThat(view.location()).isEqualTo(LOCATION);
        assertThat(view.type()).isEqualTo(SpotType.ROCKY);
        assertThat(view.seawardBearingDeg()).isEqualTo(180);
        assertThat(view.memo()).isNull();
        assertThat(view.comparisonTarget()).isTrue();
        assertThat(view.tideStationCode()).isNull();
    }

    @Test
    void 登録と編集の入力はメモと観測地点コードを省略できる() {
        SpotDraft draft = new SpotDraft("城ヶ島", LOCATION, SpotType.SURF, 0, null, false, null);

        assertThat(draft.memo()).isNull();
        assertThat(draft.tideStationCode()).isNull();
        assertThat(draft.comparisonTarget()).isFalse();
    }

    @Test
    void 入力の上限と範囲の定数はdesignの契約どおりである() {
        assertThat(SpotConstraints.NAME_MAX_LENGTH).isEqualTo(50);
        assertThat(SpotConstraints.MEMO_MAX_LENGTH).isEqualTo(1000);
        assertThat(SpotConstraints.LATITUDE_MIN).isEqualTo("20");
        assertThat(SpotConstraints.LATITUDE_MAX).isEqualTo("46");
        assertThat(SpotConstraints.LONGITUDE_MIN).isEqualTo("122");
        assertThat(SpotConstraints.LONGITUDE_MAX).isEqualTo("154");
        assertThat(SpotConstraints.BEARING_MIN_DEG).isZero();
        assertThat(SpotConstraints.BEARING_MAX_DEG).isEqualTo(359);
        assertThat(SpotConstraints.TIDE_STATION_CODE_PATTERN).isEqualTo("^[A-Za-z0-9]{2}$");
    }
}
