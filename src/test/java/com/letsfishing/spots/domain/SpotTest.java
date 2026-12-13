package com.letsfishing.spots.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class SpotTest {

    private static final SpotId ID = SpotId.generate();

    private static SpotDraft draft(
            String name, double latitude, double longitude, @Nullable String memo, @Nullable String tideCode) {
        return new SpotDraft(name, new Coordinates(latitude, longitude), SpotType.BREAKWATER, 90, memo, true, tideCode);
    }

    private static SpotDraft validDraft() {
        return draft("城ヶ島", 35.13, 139.61, "足場が良い", "ab");
    }

    @Test
    void 登録では入力を正規化して釣り場を作る() {
        Spot spot = Spot.register(ID, draft("　城ヶ島 ", 35.13, 139.61, "足場が良い", " ab "));

        assertThat(spot.id()).isEqualTo(ID);
        assertThat(spot.name().value()).isEqualTo("城ヶ島");
        assertThat(spot.location()).isEqualTo(new Coordinates(35.13, 139.61));
        assertThat(spot.type()).isEqualTo(SpotType.BREAKWATER);
        assertThat(spot.seawardBearing().valueDeg()).isEqualTo(90);
        assertThat(spot.memo()).isEqualTo("足場が良い");
        assertThat(spot.comparisonTarget()).isTrue();
        assertThat(spot.tideStationCode()).isEqualTo(TideStationCode.of("AB"));
    }

    @ParameterizedTest
    @CsvSource({"20, 139", "46, 139", "35, 122", "35, 154", "20, 122", "46, 154"})
    void 日本周辺の範囲の両端を受け付ける(double latitude, double longitude) {
        Spot spot = Spot.register(ID, draft("釣り場", latitude, longitude, null, null));

        assertThat(spot.location()).isEqualTo(new Coordinates(latitude, longitude));
    }

    @ParameterizedTest
    @CsvSource({"19.999, 139", "46.001, 139", "35, 121.999", "35, 154.001"})
    void 登録では日本周辺の範囲外を拒否する(double latitude, double longitude) {
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.register(ID, draft("釣り場", latitude, longitude, null, null)));
    }

    @Test
    void 登録では51文字の名前を拒否する() {
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.register(ID, draft("🐟".repeat(51), 35, 139, null, null)));
    }

    @Test
    void 登録では1000文字のメモを受け付け1001文字を拒否する() {
        String memo1000 = "🐟".repeat(1000);

        assertThat(Spot.register(ID, draft("釣り場", 35, 139, memo1000, null)).memo())
                .isEqualTo(memo1000);
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.register(ID, draft("釣り場", 35, 139, "あ".repeat(1001), null)));
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", "  ", "　\n"})
    void 空白だけのメモはなしにする(String memo) {
        assertThat(Spot.register(ID, draft("釣り場", 35, 139, memo, null)).memo()).isNull();
    }

    @Test
    void メモの前後の空白は除かない() {
        assertThat(Spot.register(ID, draft("釣り場", 35, 139, " 一行目\n", null)).memo())
                .isEqualTo(" 一行目\n");
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", " ", "　"})
    void 空白だけの観測地点コードは上書きなしにする(String code) {
        assertThat(Spot.register(ID, draft("釣り場", 35, 139, null, code)).tideStationCode())
                .isNull();
    }

    @ParameterizedTest
    @ValueSource(strings = {"a", "abc", "a-"})
    void 登録では形式の誤った観測地点コードを拒否する(String code) {
        assertThatIllegalArgumentException().isThrownBy(() -> Spot.register(ID, draft("釣り場", 35, 139, null, code)));
    }

    @Test
    void 登録では範囲外の方位を拒否する() {
        SpotDraft draft = new SpotDraft("釣り場", new Coordinates(35, 139), SpotType.SURF, 360, null, true, null);

        assertThatIllegalArgumentException().isThrownBy(() -> Spot.register(ID, draft));
    }

    @Test
    void 編集では識別子を保ち内容を置き換える() {
        Spot spot = Spot.register(ID, validDraft());
        SpotDraft changed =
                new SpotDraft("剱崎 ", new Coordinates(35.14, 139.68), SpotType.ROCKY, 200, null, false, null);

        Spot revised = spot.revise(changed);

        assertThat(revised.id()).isEqualTo(ID);
        assertThat(revised.name().value()).isEqualTo("剱崎");
        assertThat(revised.location()).isEqualTo(new Coordinates(35.14, 139.68));
        assertThat(revised.type()).isEqualTo(SpotType.ROCKY);
        assertThat(revised.seawardBearing().valueDeg()).isEqualTo(200);
        assertThat(revised.memo()).isNull();
        assertThat(revised.comparisonTarget()).isFalse();
        assertThat(revised.tideStationCode()).isNull();
    }

    @Test
    void 編集でも業務ルールを検査する() {
        Spot spot = Spot.register(ID, validDraft());

        assertThatIllegalArgumentException().isThrownBy(() -> spot.revise(draft("釣り場", 50, 139, null, null)));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> spot.revise(draft("釣り場", 35, 139, "あ".repeat(1001), null)));
    }

    @Test
    void 復元では日本周辺の範囲外と1001文字のメモも読める() {
        String memo = "あ".repeat(1001);

        Spot spot = Spot.restore(ID.value(), "ハワイ", 21.3, -157.8, "SURF", 270, memo, false, null);

        assertThat(spot.location()).isEqualTo(new Coordinates(21.3, -157.8));
        assertThat(spot.memo()).isEqualTo(memo);
        assertThat(spot.type()).isEqualTo(SpotType.SURF);
        assertThat(spot.comparisonTarget()).isFalse();
        assertThat(spot.tideStationCode()).isNull();
    }

    @Test
    void 復元では保存された値をそのまま使う() {
        Spot spot = Spot.restore(ID.value(), "城ヶ島", 35.13, 139.61, "ROCKY", 0, null, true, "TK");

        assertThat(spot.id()).isEqualTo(ID);
        assertThat(spot.name().value()).isEqualTo("城ヶ島");
        assertThat(spot.type()).isEqualTo(SpotType.ROCKY);
        assertThat(spot.seawardBearing().valueDeg()).isZero();
        assertThat(spot.memo()).isNull();
        assertThat(spot.tideStationCode()).isEqualTo(TideStationCode.restore("TK"));
    }

    @Test
    void 復元でも構造上の制約は検査する() {
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.restore(ID.value(), " ", 35, 139, "ROCKY", 0, null, true, null));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.restore(ID.value(), "釣り場", 91, 139, "ROCKY", 0, null, true, null));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.restore(ID.value(), "釣り場", 35, 139, "ROCKY", 360, null, true, null));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.restore(ID.value(), "釣り場", 35, 139, "ROCKY", 0, null, true, "tk"));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> Spot.restore(ID.value(), "釣り場", 35, 139, "UNKNOWN", 0, null, true, null));
    }

    @Test
    void 比較対象の切り替えは業務ルールを再検査しない() {
        Spot outOfJapan = Spot.restore(ID.value(), "ハワイ", 21.3, -157.8, "SURF", 270, null, true, null);

        Spot toggled = outOfJapan.withComparisonTarget(false);

        assertThat(toggled)
                .isEqualTo(new Spot(
                        outOfJapan.id(),
                        outOfJapan.name(),
                        outOfJapan.location(),
                        outOfJapan.type(),
                        outOfJapan.seawardBearing(),
                        outOfJapan.memo(),
                        false,
                        outOfJapan.tideStationCode()));
    }

    @Test
    void 読み取り結果に変える() {
        Spot spot = Spot.register(ID, validDraft());

        SpotView view = spot.toView();

        assertThat(view)
                .isEqualTo(new SpotView(
                        ID, "城ヶ島", new Coordinates(35.13, 139.61), SpotType.BREAKWATER, 90, "足場が良い", true, "AB"));
    }

    @Test
    void 上書きがなければ読み取り結果の観測地点コードはなし() {
        SpotView view = Spot.register(ID, draft("釣り場", 35, 139, null, null)).toView();

        assertThat(view.tideStationCode()).isNull();
        assertThat(view.memo()).isNull();
    }
}
