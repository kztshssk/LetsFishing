package com.letsfishing.spots.adapter.in.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.letsfishing.core.Coordinates;
import com.letsfishing.core.config.CoreConfig;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;

/** 釣り場の一覧画面の検査（要件 4.1、4.4、4.6）。地図の描画（Leaflet）は E2E テストで確かめる。 */
@WebMvcTest(SpotListController.class)
@Import(CoreConfig.class)
class SpotListControllerTest {

    static final UUID ID_A = UUID.fromString("00000000-0000-0000-0000-00000000000a");
    static final UUID ID_B = UUID.fromString("00000000-0000-0000-0000-00000000000b");
    static final UUID ID_C = UUID.fromString("00000000-0000-0000-0000-00000000000c");

    @Autowired
    MockMvcTester mvc;

    @MockitoBean
    FindSpotsUseCase findSpots;

    @Test
    void ユースケースが返した順に名前と日本語の種別と方位と比較対象を表で出す() {
        given(findSpots.findAll())
                .willReturn(List.of(
                        spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null),
                        spot(ID_B, "城ヶ島の磯", SpotType.ROCKY, 225, false, null),
                        spot(ID_C, "湘南のサーフ", SpotType.SURF, 0, true, null)));

        String html = render("/spots");

        assertThat(html)
                .containsSubsequence(
                        "<table",
                        "名前",
                        "種別",
                        "海側の方位",
                        "比較対象",
                        "観測地点コード",
                        "相模湾の堤防",
                        "堤防",
                        "180°",
                        "はい",
                        "城ヶ島の磯",
                        "磯",
                        "225°",
                        "いいえ",
                        "湘南のサーフ",
                        "サーフ",
                        "0°",
                        "はい",
                        "</table>")
                .contains("href=\"/spots/" + ID_A + "/edit\"")
                .contains("id=\"comparison-target-" + ID_A + "\"")
                .doesNotContain("BREAKWATER")
                .doesNotContain("釣り場がまだ登録されていません");
    }

    @Test
    void 観測地点コードの上書きがある釣り場だけコードを出す() {
        given(findSpots.findAll())
                .willReturn(List.of(
                        spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, "QS"),
                        spot(ID_B, "城ヶ島の磯", SpotType.ROCKY, 225, false, null)));

        String html = render("/spots");

        assertThat(html)
                .containsSubsequence("相模湾の堤防", "<td class=\"tide-station-code\">QS</td>", "城ヶ島の磯")
                .containsSubsequence("城ヶ島の磯", "<td class=\"tide-station-code\"></td>");
    }

    @Test
    void 釣り場が0件なら登録がない旨と新規登録への導線と地図の要素を出す() {
        given(findSpots.findAll()).willReturn(List.of());

        String html = render("/spots");

        assertThat(html)
                .contains("釣り場がまだ登録されていません")
                .contains("href=\"/spots/new\"")
                .contains("id=\"spot-list-map\"")
                .contains("data-spots=\"[]\"")
                .doesNotContain("<table");
    }

    @Test
    void 地図のマーカーの情報をJSONにして地図の要素の属性に入れる() {
        given(findSpots.findAll()).willReturn(List.of(spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null)));

        String html = render("/spots");

        assertThat(html)
                .contains("data-spots=\"[{&quot;id&quot;:&quot;" + ID_A + "&quot;,"
                        + "&quot;name&quot;:&quot;相模湾の堤防&quot;,"
                        + "&quot;latitude&quot;:35.3,"
                        + "&quot;longitude&quot;:139.5,"
                        + "&quot;typeLabel&quot;:&quot;堤防&quot;,"
                        + "&quot;bearingDeg&quot;:180,"
                        + "&quot;editPath&quot;:&quot;/spots/" + ID_A + "/edit&quot;}]\"");
    }

    @Test
    void 名前にscriptを含んでも表と地図の属性の両方でエスケープする() {
        given(findSpots.findAll())
                .willReturn(
                        List.of(spot(ID_A, "<script>alert('x')</script>\"堤防", SpotType.BREAKWATER, 180, true, null)));

        String html = render("/spots");

        assertThat(html)
                .doesNotContain("<script>alert")
                .contains("<a href=\"/spots/" + ID_A
                        + "/edit\">&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;&quot;堤防</a>")
                .contains("&quot;name&quot;:&quot;&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;\\&quot;堤防&quot;");
    }

    @Test
    void 削除の告知を出す() {
        given(findSpots.findAll()).willReturn(List.of());

        assertThat(render("/spots?notice=deleted")).contains("削除しました");
    }

    @Test
    void 見つからなかった告知を出す() {
        given(findSpots.findAll()).willReturn(List.of());

        assertThat(render("/spots?notice=not-found")).contains("釣り場が見つかりませんでした");
    }

    @Test
    void 知らない告知は無視して入力した値を画面に出さない() {
        given(findSpots.findAll()).willReturn(List.of());

        String html = render("/spots?notice=<script>alert(1)</script>");

        assertThat(html)
                .doesNotContain("<script>alert")
                .doesNotContain("alert(1)")
                .doesNotContain("class=\"notice\"")
                .doesNotContain("削除しました")
                .doesNotContain("見つかりませんでした");
    }

    @Test
    void 告知がなければ告知の欄を出さない() {
        given(findSpots.findAll()).willReturn(List.of());

        assertThat(render("/spots")).doesNotContain("class=\"notice\"");
    }

    @Test
    void 共通レイアウトの中に新規登録への導線と題名を出す() {
        given(findSpots.findAll()).willReturn(List.of(spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null)));

        String html = render("/spots");

        assertThat(html)
                .contains("<title>釣り場の一覧 - LetsFishing</title>")
                .containsSubsequence("</header>", "<main", "href=\"/spots/new\"", "</main>", "<footer")
                .contains("© OpenStreetMap contributors")
                .doesNotContain("th:");
    }

    @Test
    void 要求のたびに保存先から読み直して他の利用者の変更を反映する() {
        given(findSpots.findAll())
                .willReturn(List.of(spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null)))
                .willReturn(List.of(
                        spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null),
                        spot(ID_B, "城ヶ島の磯", SpotType.ROCKY, 225, false, null)));

        assertThat(render("/spots")).doesNotContain("城ヶ島の磯");
        assertThat(render("/spots")).contains("城ヶ島の磯");
        verify(findSpots, times(2)).findAll();
    }

    private String render(String path) {
        MvcTestResult result = mvc.get().uri(path).exchange();
        assertThat(result).hasStatusOk().hasViewName("spots/list");
        return new String(result.getResponse().getContentAsByteArray(), StandardCharsets.UTF_8);
    }

    private static SpotView spot(
            UUID id, String name, SpotType type, int bearing, boolean comparisonTarget, String tideStationCode) {
        return new SpotView(
                new SpotId(id),
                name,
                new Coordinates(35.3, 139.5),
                type,
                bearing,
                null,
                comparisonTarget,
                tideStationCode);
    }
}
