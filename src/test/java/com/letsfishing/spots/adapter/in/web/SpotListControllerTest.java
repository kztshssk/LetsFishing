package com.letsfishing.spots.adapter.in.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import com.letsfishing.core.Coordinates;
import com.letsfishing.core.config.CoreConfig;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;

/** 釣り場の一覧画面と、比較対象の切り替え・削除の検査（要件 4.1、4.4、4.5、4.6、5.4、6.1〜6.4）。地図の描画（Leaflet）は E2E テストで確かめる。 */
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

    @MockitoBean
    ManageSpotsUseCase manageSpots;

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
    void 一覧画面ではLeafletと一覧の地図を読み込み地図の要素からマーカーを置く() {
        given(findSpots.findAll()).willReturn(List.of());

        String html = render("/spots");

        // Leaflet は地図のある画面だけが共通レイアウトの scripts で読み込む（WebJars の版付きのパスに書き換わる）
        assertThat(html)
                .containsSubsequence(
                        "id=\"spot-list-map\"",
                        "</footer>",
                        "<link rel=\"stylesheet\" href=\"/webjars/leaflet/",
                        "/dist/leaflet.css\"",
                        "<script src=\"/webjars/leaflet/",
                        "/dist/leaflet.js\"></script>",
                        "<script type=\"module\">",
                        "import { initSpotListMap } from \"/js/spots/spot-list-map.js\";",
                        "initSpotListMap(document.getElementById(\"spot-list-map\"));",
                        "</script>",
                        "</body>");
    }

    // --- 地図（spots/spot-list-map.js。ブラウザの中の動きは E2E テストで確かめる） ---

    @Test
    void 一覧の地図のスクリプトを配信しマーカーとポップアップをHTMLとして解釈しない方法で作る() {
        String listMap = staticText("/js/spots/spot-list-map.js");

        assertThat(listMap)
                .contains("export function initSpotListMap(")
                .contains("import { createBaseMap, showJapan } from \"/js/core/base-map.js\"")
                // data-spots の JSON からマーカーを置く（要件 4.2）
                .contains("JSON.parse(")
                .contains("dataset.spots")
                .contains("L.marker(")
                // 0件は日本全体、1件はその地点をズーム 12、2件以上は全マーカーが収まる範囲（要件 4.2、4.4）
                .contains("showJapan(map)")
                .contains("setView(")
                .contains("12")
                .contains("fitBounds(")
                .contains("L.latLngBounds(")
                // ポップアップは DOM と textContent で作り、編集画面へのリンクを出す（要件 4.3）
                .contains("bindPopup(")
                .contains("textContent")
                .contains("editPath")
                .contains("編集する")
                // E2E テストのための地図の状態
                .contains("dataset.markerCount")
                // 利用者の入力を HTML として解釈させない
                .doesNotContain("innerHTML")
                .doesNotContain("insertAdjacentHTML")
                .doesNotContain("outerHTML");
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

    @Test
    void 一覧の各行に比較対象の切り替えの部品と確認つきの削除の操作を置く() {
        given(findSpots.findAll())
                .willReturn(List.of(
                        spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, true, null),
                        spot(ID_B, "城ヶ島の磯", SpotType.ROCKY, 225, false, null)));

        String html = render("/spots");

        assertThat(html)
                .containsSubsequence(
                        "id=\"comparison-target-" + ID_A + "\"",
                        "hx-put=\"/spots/" + ID_A + "/comparison-target\"",
                        "hx-vals=\"{&quot;comparisonTarget&quot;: &quot;false&quot;}\"",
                        "hx-delete=\"/spots/" + ID_A + "\"",
                        "hx-confirm=\"「相模湾の堤防」を削除します。よろしいですか？\"",
                        "id=\"comparison-target-" + ID_B + "\"",
                        "hx-put=\"/spots/" + ID_B + "/comparison-target\"",
                        "hx-vals=\"{&quot;comparisonTarget&quot;: &quot;true&quot;}\"",
                        "hx-delete=\"/spots/" + ID_B + "\"");
    }

    @Test
    void 比較対象の切り替えは保存してその行の部分HTMLだけを新しい状態で返す() {
        given(manageSpots.changeComparisonTarget(new SpotId(ID_A), false))
                .willReturn(spot(ID_A, "相模湾の堤防", SpotType.BREAKWATER, 180, false, null));

        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", ID_A)
                .header("HX-Request", "true")
                .param("comparisonTarget", "false")
                .exchange();

        assertThat(result).hasStatusOk().hasViewName("spots/fragments/comparison-toggle :: toggle");
        String html = body(result);
        assertThat(html)
                .startsWith("<div")
                .contains("id=\"comparison-target-" + ID_A + "\"")
                .contains("hx-put=\"/spots/" + ID_A + "/comparison-target\"")
                .contains("hx-target=\"this\"")
                .contains("hx-swap=\"outerHTML\"")
                .contains("hx-vals=\"{&quot;comparisonTarget&quot;: &quot;true&quot;}\"")
                .contains("いいえ")
                .doesNotContain("checked")
                .doesNotContain("<html")
                .doesNotContain("<footer");
        verify(manageSpots).changeComparisonTarget(new SpotId(ID_A), false);
    }

    @Test
    void 比較対象を有効にしたら有効の状態と無効にする値を返す() {
        given(manageSpots.changeComparisonTarget(new SpotId(ID_B), true))
                .willReturn(spot(ID_B, "城ヶ島の磯", SpotType.ROCKY, 225, true, null));

        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", ID_B)
                .header("HX-Request", "true")
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(result).hasStatusOk();
        assertThat(body(result))
                .contains("checked")
                .contains("はい")
                .contains("hx-vals=\"{&quot;comparisonTarget&quot;: &quot;false&quot;}\"");
    }

    @Test
    void 切り替えの対象がなければ404で同じ場所に見つからない旨と再読み込みの操作を返す() {
        given(manageSpots.changeComparisonTarget(new SpotId(ID_A), true))
                .willThrow(new SpotNotFoundException(new SpotId(ID_A)));

        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", ID_A)
                .header("HX-Request", "true")
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND).hasViewName("spots/fragments/comparison-toggle :: toggle");
        assertThat(body(result))
                .startsWith("<div")
                .contains("id=\"comparison-target-" + ID_A + "\"")
                .contains("見つかりません")
                .contains("href=\"/spots\"")
                .doesNotContain("hx-put")
                .doesNotContain("<html");
    }

    @Test
    void 識別子がUUIDとして読めない切り替えは404で見つからない旨を返す() {
        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", "not-a-uuid")
                .header("HX-Request", "true")
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND).hasViewName("spots/fragments/comparison-toggle :: toggle");
        assertThat(body(result)).contains("見つかりません").contains("href=\"/spots\"");
        verifyNoInteractions(manageSpots);
    }

    @Test
    void 比較対象の値が真偽値でなければ404ではなく400にする() {
        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", ID_A)
                .header("HX-Request", "true")
                .param("comparisonTarget", "maybe")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.BAD_REQUEST);
        verifyNoInteractions(manageSpots);
    }

    @Test
    void htmxでない要求で対象がなければ共通レイアウトの中に見つからない旨と一覧への導線を404で出す() {
        given(manageSpots.changeComparisonTarget(new SpotId(ID_A), true))
                .willThrow(new SpotNotFoundException(new SpotId(ID_A)));

        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", ID_A)
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND).hasViewName("spots/not-found");
        assertThat(body(result))
                .contains("<title>釣り場が見つかりません - LetsFishing</title>")
                .containsSubsequence("</header>", "<main", "釣り場が見つかりません", "href=\"/spots\"", "</main>", "<footer")
                .doesNotContain("th:");
    }

    @Test
    void htmxでない要求で識別子が読めなければ見つからない画面を404で出す() {
        MvcTestResult result = mvc.put()
                .uri("/spots/{id}/comparison-target", "not-a-uuid")
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND).hasViewName("spots/not-found");
    }

    @Test
    void 削除したら一覧へ移って削除した告知を出すようにHX_Redirectを返す() {
        MvcTestResult result = mvc.delete()
                .uri("/spots/{id}", ID_A)
                .header("HX-Request", "true")
                .exchange();

        assertThat(result).hasStatusOk().hasHeader("HX-Redirect", "/spots?notice=deleted");
        verify(manageSpots).delete(new SpotId(ID_A));
    }

    @Test
    void 削除の対象がなければ一覧へ移って見つからなかった告知を出すようにHX_Redirectを返す() {
        willThrow(new SpotNotFoundException(new SpotId(ID_A)))
                .given(manageSpots)
                .delete(new SpotId(ID_A));

        MvcTestResult result = mvc.delete()
                .uri("/spots/{id}", ID_A)
                .header("HX-Request", "true")
                .exchange();

        assertThat(result).hasStatusOk().hasHeader("HX-Redirect", "/spots?notice=not-found");
    }

    @Test
    void 削除の識別子がUUIDとして読めなければ削除せずに見つからなかった告知へ移す() {
        MvcTestResult result = mvc.delete()
                .uri("/spots/{id}", "not-a-uuid")
                .header("HX-Request", "true")
                .exchange();

        assertThat(result).hasStatusOk().hasHeader("HX-Redirect", "/spots?notice=not-found");
        verify(manageSpots, never()).delete(any());
    }

    private String render(String path) {
        MvcTestResult result = mvc.get().uri(path).exchange();
        assertThat(result).hasStatusOk().hasViewName("spots/list");
        return body(result);
    }

    private String staticText(String uri) {
        MvcTestResult result = mvc.get().uri(uri).exchange();
        assertThat(result).hasStatusOk();
        return body(result);
    }

    private static String body(MvcTestResult result) {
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
