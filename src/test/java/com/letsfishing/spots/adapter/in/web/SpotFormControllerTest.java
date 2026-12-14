package com.letsfishing.spots.adapter.in.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import com.letsfishing.core.Coordinates;
import com.letsfishing.core.config.CoreConfig;
import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotStorageException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.regex.Pattern;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MockMvcTester.MockMvcRequestBuilder;
import org.springframework.test.web.servlet.assertj.MvcTestResult;

/**
 * 新規・編集のフォームの表示、入力の検証、保存と保存の失敗の扱い（要件 1.3〜1.8、2.1〜2.9、3.2、5.1〜5.4）。地図の動き（Leaflet）は E2E テストで確かめる。
 */
@WebMvcTest(SpotFormController.class)
@Import(CoreConfig.class)
@ExtendWith(OutputCaptureExtension.class)
class SpotFormControllerTest {

    static final UUID ID_A = UUID.fromString("00000000-0000-0000-0000-00000000000a");

    static final String BEARING_HELP = "岸から海へ向かう方向です。北を0°とし、時計回りに数えます（例: 南に開けた海岸は180°）";

    @Autowired
    MockMvcTester mvc;

    @MockitoBean
    FindSpotsUseCase findSpots;

    @MockitoBean
    ManageSpotsUseCase manageSpots;

    @BeforeEach
    void 名前は既定で使える() {
        given(manageSpots.isNameAvailable(any(), any())).willReturn(true);
    }

    // --- 表示 ---

    @Test
    void 新規のフォームは種別の3つの選択肢と有効な比較対象と方位の説明を出す() {
        MvcTestResult result = mvc.get().uri("/spots/new").exchange();

        assertThat(result).hasStatusOk();
        String html = body(result);
        assertThat(html)
                .contains("action=\"/spots\"")
                .contains("method=\"post\"")
                .contains("<option value=\"BREAKWATER\">堤防</option>")
                .contains("<option value=\"ROCKY\">磯</option>")
                .contains("<option value=\"SURF\">サーフ</option>")
                .contains(BEARING_HELP)
                .contains("id=\"spot-form-map\"")
                .doesNotContain("class=\"spot-delete\"");
        assertThat(countOccurrences(html, "<option value=\"")).isEqualTo(3);
        assertThat(html)
                .containsPattern("<input type=\"checkbox\" id=\"comparisonTarget1\" name=\"comparisonTarget\""
                        + " value=\"true\" checked=\"checked\"");
    }

    @Test
    void 編集のフォームは現在の値を入れて編集の送信先と削除の操作を出す() {
        given(findSpots.findById(new SpotId(ID_A)))
                .willReturn(Optional.of(new SpotView(
                        new SpotId(ID_A),
                        "城ヶ島の磯",
                        new Coordinates(35.134567, 139.612345),
                        SpotType.ROCKY,
                        225,
                        "南西のうねりに注意",
                        false,
                        "QS")));

        MvcTestResult result = mvc.get().uri("/spots/{id}/edit", ID_A).exchange();

        assertThat(result).hasStatusOk();
        assertThat(body(result))
                .contains("action=\"/spots/" + ID_A + "\"")
                .contains("value=\"城ヶ島の磯\"")
                .contains("value=\"35.134567\"")
                .contains("value=\"139.612345\"")
                .contains("<option value=\"ROCKY\" selected=\"selected\">磯</option>")
                .contains("value=\"225\"")
                .contains(">南西のうねりに注意</textarea>")
                .contains("value=\"QS\"")
                .doesNotContain("checked=\"checked\"")
                .contains("hx-delete=\"/spots/" + ID_A + "\"")
                .contains("「城ヶ島の磯」を削除します。よろしいですか？");
    }

    // --- 地図（spots/spot-form-map.js。ブラウザの中の動きは E2E テストで確かめる） ---

    @Test
    void 新規のフォームではLeafletとフォームの地図を読み込み方位指定の操作と案内を置く() {
        MvcTestResult result = mvc.get().uri("/spots/new").exchange();

        assertThat(result).hasStatusOk();
        assertFormMapWired(body(result));
    }

    @Test
    void 編集のフォームでも現在の値から地図を作るスクリプトを読み込む() {
        given(findSpots.findById(new SpotId(ID_A))).willReturn(Optional.of(savedSpotA()));

        MvcTestResult result = mvc.get().uri("/spots/{id}/edit", ID_A).exchange();

        assertThat(result).hasStatusOk();
        // 地図は入力欄の値（35.1, 139.6, 225）からマーカーと矢印を戻す（要件 5.1）
        assertThat(body(result))
                .contains("value=\"35.1\"")
                .contains("value=\"139.6\"")
                .contains("value=\"225\"");
        assertFormMapWired(body(result));
    }

    @Test
    void 検証エラーの再表示でも地図を作るスクリプトを読み込む() {
        MvcTestResult result = validPost("/spots", "seawardBearingDeg", "400").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        // 再表示でも入力した位置と方位の欄の値から地図の状態を作る（要件 2.9）
        assertThat(body(result)).contains("value=\"35.1\"").contains("value=\"400\"");
        assertFormMapWired(body(result));
    }

    @Test
    void 方位の計算とフォームの地図のスクリプトを配信する() {
        String geo = staticText("/js/spots/geo.js");
        assertThat(geo)
                .contains("export function initialBearingDeg(from, to)")
                // 大圏の初期方位を整数に丸めて 0〜359 に収める（要件 3.1、3.4）
                .contains("Math.atan2(")
                .contains("Math.round(")
                .contains("% 360) + 360) % 360");

        String formMap = staticText("/js/spots/spot-form-map.js");
        assertThat(formMap)
                .contains("export function initSpotFormMap(")
                .contains("from \"/js/core/base-map.js\"")
                .contains("import { initialBearingDeg } from \"/js/spots/geo.js\"")
                // クリックで置き、ドラッグで動かす（要件 1.1、1.2）
                .contains("draggable: true")
                .contains("\"dragend\"")
                .contains("toFixed(6)")
                // 方位の矢印は回転させた DivIcon（要件 3.3）
                .contains("L.divIcon(")
                .contains("rotate(")
                // E2E テストのための地図の状態
                .contains("dataset.hasMarker")
                .contains("dataset.arrowDeg")
                .contains("dataset.picking")
                // 利用者の入力を HTML として解釈させない
                .doesNotContain("innerHTML")
                .doesNotContain("bindPopup");

        assertThat(staticText("/css/app.css")).contains(".bearing-arrow");
    }

    private void assertFormMapWired(String html) {
        assertThat(html)
                .containsSubsequence(
                        "id=\"spot-form-map\"",
                        "data-pick-button=\"bearing-pick\"",
                        "data-pick-guidance=\"bearing-pick-guidance\"",
                        "data-picking-hint=\"bearing-picking-hint\"",
                        "<button type=\"button\" id=\"bearing-pick\"",
                        "aria-pressed=\"false\"",
                        "hidden",
                        ">地図で方位を指定</button>",
                        "id=\"bearing-pick-guidance\"",
                        "hidden",
                        ">先に地図で位置を指定してください</p>",
                        "id=\"bearing-picking-hint\"",
                        "hidden",
                        ">地図上の海側の地点をクリックしてください。もう一度ボタンを押すと取り消します。</p>",
                        "</footer>",
                        "<link rel=\"stylesheet\" href=\"/webjars/leaflet/",
                        "/dist/leaflet.css\"",
                        "<script src=\"/webjars/leaflet/",
                        "/dist/leaflet.js\"></script>",
                        "<script type=\"module\">",
                        "import { initSpotFormMap } from \"/js/spots/spot-form-map.js\";",
                        "initSpotFormMap(document.getElementById(\"spot-form-map\"));",
                        "</script>",
                        "</body>");
    }

    private String staticText(String uri) {
        MvcTestResult result = mvc.get().uri(uri).exchange();
        assertThat(result).hasStatusOk();
        return body(result);
    }

    @Test
    void 存在しない釣り場の編集は見つからない旨と一覧への導線を404で出す() {
        given(findSpots.findById(new SpotId(ID_A))).willReturn(Optional.empty());

        MvcTestResult result = mvc.get().uri("/spots/{id}/edit", ID_A).exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND);
        assertThat(body(result)).contains("釣り場が見つかりません").contains("href=\"/spots\"");
    }

    @Test
    void 識別子が読めない編集も404で見つからない旨を出す() {
        MvcTestResult result = mvc.get().uri("/spots/not-a-uuid/edit").exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND);
        assertThat(body(result)).contains("釣り場が見つかりません").contains("href=\"/spots\"");
    }

    // --- 入力の検証 ---

    @Test
    void 複数の項目の誤りをすべて422で示し入力した値を残す() {
        MvcTestResult result = post("/spots")
                .param("name", "　 ")
                .param("latitude", "")
                .param("longitude", "")
                .param("type", "")
                .param("seawardBearingDeg", "400")
                .param("memo", "あ".repeat(1001))
                .param("tideStationCode", "a-")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("名前を入力してください")
                .contains("地図で位置を指定してください")
                .contains("種別を選んでください")
                .contains("海側の方位は0〜359の整数で入力してください")
                .contains("メモは1000文字以内で入力してください")
                .contains("観測地点コードは英数字2文字で入力してください")
                .contains("value=\"400\"")
                .contains(">" + "あ".repeat(1001) + "</textarea>")
                .contains("value=\"a-\"");
        verify(manageSpots, never()).register(any());
        // 名前が未入力なら重複を問い合わせない
        verify(manageSpots, never()).isNameAvailable(any(), any());
    }

    @Test
    void 位置が両方ないときのエラーは地図の近くに1つだけ出す() {
        MvcTestResult result =
                validPost("/spots", "latitude", "", "longitude", "").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        String html = body(result);
        // エラーの文言は1回だけ（方位指定の案内「先に地図で位置を指定してください」は別の文言として数えない）
        assertThat(countOccurrences(html, ">地図で位置を指定してください<")).isEqualTo(1);
        assertThat(html).containsSubsequence("id=\"spot-form-map\"", "id=\"location-errors\"", "地図で位置を指定してください");
    }

    @Test
    void 整数でない方位は方位欄のエラーにして入力した値を残す() {
        MvcTestResult result = validPost("/spots", "seawardBearingDeg", "12.5").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("海側の方位は0〜359の整数で入力してください")
                .contains("value=\"12.5\"")
                .contains("value=\"35.1\"")
                .contains("value=\"139.6\"");
    }

    @Test
    void 種別にない値は種別欄のエラーにする() {
        MvcTestResult result = validPost("/spots", "type", "boat").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result)).contains("種別を選んでください");
    }

    @Test
    void 日本周辺の外の緯度は範囲外のエラーにする() {
        MvcTestResult result = validPost("/spots", "latitude", "19.9").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("日本周辺（緯度20〜46度、経度122〜154度）の位置を指定してください")
                .contains("value=\"19.9\"");
    }

    @Test
    void 数値でない経度は位置のエラーにして入力した値を残す() {
        MvcTestResult result = validPost("/spots", "longitude", "abc").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result)).contains("位置は数値で指定してください").contains("value=\"abc\"");
    }

    @Test
    void 名前の重複とほかの項目の誤りを同時に422で示す() {
        given(manageSpots.isNameAvailable("相模湾の堤防", null)).willReturn(false);

        MvcTestResult result = validPost("/spots", "name", "　相模湾の堤防 ", "seawardBearingDeg", "-1")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("同じ名前の釣り場がすでにあります")
                .contains("海側の方位は0〜359の整数で入力してください")
                .contains("value=\"相模湾の堤防\"");
        verify(manageSpots).isNameAvailable("相模湾の堤防", null);
    }

    @Test
    void 編集の検証エラーでは自分自身を除いて重複を問い合わせ編集の送信先で再表示する() {
        given(findSpots.findById(new SpotId(ID_A)))
                .willReturn(Optional.of(new SpotView(
                        new SpotId(ID_A),
                        "城ヶ島の磯",
                        new Coordinates(35.1, 139.6),
                        SpotType.ROCKY,
                        225,
                        null,
                        true,
                        null)));
        given(manageSpots.isNameAvailable(eq("城ヶ島の磯"), eq(new SpotId(ID_A)))).willReturn(true);

        MvcTestResult result = validPost("/spots/" + ID_A, "name", "城ヶ島の磯", "seawardBearingDeg", "360")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("action=\"/spots/" + ID_A + "\"")
                .contains("海側の方位は0〜359の整数で入力してください")
                .doesNotContain("同じ名前の釣り場がすでにあります")
                .contains("hx-delete=\"/spots/" + ID_A + "\"");
        verify(manageSpots).isNameAvailable("城ヶ島の磯", new SpotId(ID_A));
        verify(manageSpots, never()).update(any(), any());
    }

    @Test
    void 名前は絵文字を含めコードポイントで50文字まで受け付け51文字はエラーにする() {
        String emoji = "🐟"; // 魚の絵文字（UTF-16 では2単位）

        MvcTestResult ok = validPost("/spots", "name", emoji.repeat(50), "seawardBearingDeg", "x")
                .exchange();
        MvcTestResult tooLong = validPost("/spots", "name", emoji.repeat(51), "seawardBearingDeg", "x")
                .exchange();

        assertThat(body(ok)).doesNotContain("名前は50文字以内で入力してください");
        assertThat(body(tooLong)).contains("名前は50文字以内で入力してください");
    }

    @Test
    void 名前の前後の全角スペースを除いてから文字数を数える() {
        MvcTestResult result = validPost("/spots", "name", "　" + "あ".repeat(50) + "　", "seawardBearingDeg", "x")
                .exchange();

        assertThat(body(result)).doesNotContain("名前は50文字以内で入力してください").contains("value=\"" + "あ".repeat(50) + "\"");
        verify(manageSpots).isNameAvailable("あ".repeat(50), null);
    }

    @Test
    void 観測地点コードの前後の空白を除いて形式を確かめ空白だけなら未入力にする() {
        MvcTestResult trimmed = validPost("/spots", "tideStationCode", "　qs ", "seawardBearingDeg", "x")
                .exchange();
        MvcTestResult blank = validPost("/spots", "tideStationCode", "　", "seawardBearingDeg", "x")
                .exchange();

        assertThat(body(trimmed)).doesNotContain("観測地点コードは英数字2文字で入力してください").contains("value=\"qs\"");
        assertThat(body(blank)).doesNotContain("観測地点コードは英数字2文字で入力してください");
    }

    @Test
    void メモは1000文字まで受け付ける() {
        MvcTestResult result = validPost("/spots", "memo", "あ".repeat(1000), "seawardBearingDeg", "x")
                .exchange();

        assertThat(body(result)).doesNotContain("メモは1000文字以内で入力してください");
    }

    @Test
    void チェックを外した比較対象は再表示でも外れたままにする() {
        MvcTestResult result = post("/spots")
                .param("name", "相模湾の堤防")
                .param("latitude", "35.1")
                .param("longitude", "139.6")
                .param("type", "BREAKWATER")
                .param("seawardBearingDeg", "x")
                .param("_comparisonTarget", "on")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result)).doesNotContain("checked=\"checked\"");
    }

    // --- 保存 ---

    @Test
    void 登録に成功したら一覧へ303で相対リダイレクトしメモをそのまま渡す() {
        MvcTestResult result = validPost(
                        "/spots", "name", " 相模湾の堤防　", "memo", "  朝マズメ\n南風に注意  ", "tideStationCode", " qs ")
                .exchange();

        assertThat(result).hasStatus(HttpStatus.SEE_OTHER).hasHeader("Location", "/spots");
        verify(manageSpots)
                .register(new SpotDraft(
                        "相模湾の堤防",
                        new Coordinates(35.1, 139.6),
                        SpotType.BREAKWATER,
                        180,
                        "  朝マズメ\n南風に注意  ",
                        true,
                        "qs"));
    }

    @Test
    void 編集に成功したら対象の識別子で更新し一覧へ303でリダイレクトする() {
        MvcTestResult result =
                validPost("/spots/" + ID_A, "tideStationCode", "QS").exchange();

        assertThat(result).hasStatus(HttpStatus.SEE_OTHER).hasHeader("Location", "/spots");
        verify(manageSpots)
                .update(
                        new SpotId(ID_A),
                        new SpotDraft(
                                "相模湾の堤防", new Coordinates(35.1, 139.6), SpotType.BREAKWATER, 180, null, true, "QS"));
    }

    @Test
    void 観測地点コードを空欄にした編集は上書きの解除として渡す() {
        MvcTestResult result =
                validPost("/spots/" + ID_A, "tideStationCode", "　").exchange();

        assertThat(result).hasStatus(HttpStatus.SEE_OTHER);
        ArgumentCaptor<SpotDraft> draft = ArgumentCaptor.forClass(SpotDraft.class);
        verify(manageSpots).update(eq(new SpotId(ID_A)), draft.capture());
        assertThat(draft.getValue().tideStationCode()).isNull();
    }

    @Test
    void 保存のときの重複は名前欄のエラーとして入力した値を保ったまま422で再表示する() {
        given(manageSpots.register(any())).willThrow(new DuplicateSpotNameException("相模湾の堤防"));

        MvcTestResult result = validPost("/spots", "memo", "南風に注意").exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("action=\"/spots\"")
                .contains("同じ名前の釣り場がすでにあります")
                .contains("value=\"相模湾の堤防\"")
                .contains("value=\"35.1\"")
                .contains("value=\"139.6\"")
                .contains("value=\"180\"")
                .contains(">南風に注意</textarea>")
                .doesNotContain("保存できませんでした");
    }

    @Test
    void 編集の保存のときの重複は編集の送信先と削除の操作を保って422で再表示する() {
        given(findSpots.findById(new SpotId(ID_A))).willReturn(Optional.of(savedSpotA()));
        willThrow(new DuplicateSpotNameException("相模湾の堤防")).given(manageSpots).update(eq(new SpotId(ID_A)), any());

        MvcTestResult result = validPost("/spots/" + ID_A).exchange();

        assertThat(result).hasStatus(HttpStatus.UNPROCESSABLE_CONTENT);
        assertThat(body(result))
                .contains("action=\"/spots/" + ID_A + "\"")
                .contains("同じ名前の釣り場がすでにあります")
                .contains("value=\"相模湾の堤防\"")
                .contains("「城ヶ島の磯」を削除します。よろしいですか？");
    }

    @Test
    void 保存先の障害はERRORを1回記録し保存できなかった旨と入力値を503で再表示する(CapturedOutput output) {
        String memo = "秘密のポイントは赤灯台の先";
        given(manageSpots.register(any()))
                .willThrow(new SpotStorageException("failed to save spot", new IllegalStateException("db down")));

        MvcTestResult result =
                validPost("/spots", "memo", memo, "tideStationCode", "QS").exchange();

        assertThat(result).hasStatus(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(body(result))
                .contains("保存できませんでした。時間をおいて再度お試しください。")
                .contains("action=\"/spots\"")
                .contains("value=\"相模湾の堤防\"")
                .contains("value=\"35.1\"")
                .contains("value=\"139.6\"")
                .contains("<option value=\"BREAKWATER\" selected=\"selected\">堤防</option>")
                .contains("value=\"180\"")
                .contains(">" + memo + "</textarea>")
                .contains("value=\"QS\"")
                .doesNotContain("入力に誤りがあります");
        String log = output.getAll();
        assertThat(log.split(Pattern.quote("SpotStorageException: failed to save spot"), -1))
                .hasSize(2);
        assertThat(log).contains("ERROR").doesNotContain(memo);
    }

    @Test
    void 編集の保存先の障害も入力値を保ったまま編集の送信先で503で再表示する() {
        willThrow(new SpotStorageException("failed to save spot", new IllegalStateException("db down")))
                .given(manageSpots)
                .update(eq(new SpotId(ID_A)), any());

        MvcTestResult result = validPost("/spots/" + ID_A).exchange();

        assertThat(result).hasStatus(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(body(result))
                .contains("保存できませんでした。時間をおいて再度お試しください。")
                .contains("action=\"/spots/" + ID_A + "\"")
                .contains("value=\"相模湾の堤防\"");
    }

    @Test
    void 存在しない釣り場の編集の保存は見つからない旨を404で出す() {
        willThrow(new SpotNotFoundException(new SpotId(ID_A)))
                .given(manageSpots)
                .update(eq(new SpotId(ID_A)), any());

        MvcTestResult result = validPost("/spots/" + ID_A).exchange();

        assertThat(result).hasStatus(HttpStatus.NOT_FOUND);
        assertThat(body(result)).contains("釣り場が見つかりません").contains("href=\"/spots\"");
    }

    // --- 補助 ---

    private static SpotView savedSpotA() {
        return new SpotView(
                new SpotId(ID_A), "城ヶ島の磯", new Coordinates(35.1, 139.6), SpotType.ROCKY, 225, null, true, null);
    }

    /** 正しい値をそろえた要求。overrides（項目名と値の組）で一部の項目を置き換えて誤りにする。 */
    private MockMvcRequestBuilder validPost(String uri, String... overrides) {
        Map<String, String> params = new LinkedHashMap<>();
        params.put("name", "相模湾の堤防");
        params.put("latitude", "35.1");
        params.put("longitude", "139.6");
        params.put("type", "BREAKWATER");
        params.put("seawardBearingDeg", "180");
        params.put("comparisonTarget", "true");
        params.put("_comparisonTarget", "on");
        for (int i = 0; i < overrides.length; i += 2) {
            params.put(overrides[i], overrides[i + 1]);
        }
        MockMvcRequestBuilder builder = post(uri);
        params.forEach((name, value) -> builder.param(name, value));
        return builder;
    }

    private MockMvcRequestBuilder post(String uri) {
        return mvc.post().uri(uri);
    }

    private static String body(MvcTestResult result) {
        return new String(result.getResponse().getContentAsByteArray(), StandardCharsets.UTF_8);
    }

    private static int countOccurrences(String text, String part) {
        int count = 0;
        int from = 0;
        while ((from = text.indexOf(part, from)) >= 0) {
            count++;
            from += part.length();
        }
        return count;
    }
}
