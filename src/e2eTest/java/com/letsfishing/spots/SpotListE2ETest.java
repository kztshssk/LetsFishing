package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.Coordinates;
import com.letsfishing.e2e.E2ETestBase;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Request;
import com.microsoft.playwright.Response;
import com.microsoft.playwright.assertions.PlaywrightAssertions;
import com.microsoft.playwright.options.AriaRole;
import com.microsoft.playwright.options.BoundingBox;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Pattern;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

/**
 * 一覧の地図、比較対象の切り替え、削除の流れを、ブラウザで操作して確かめる（design.md「テスト戦略」の「E2E テスト」の一覧の地図、比較対象の切り替えと削除）。
 *
 * <p>互いに離れた3つの釣り場（北海道・関東・九州）を入れておき、全マーカーが収まる範囲の表示を意味のあるものにする。
 */
class SpotListE2ETest extends E2ETestBase {

    private static final String HOKKAIDO = "E2E の堤防 北海道";
    private static final String KANTO = "E2E のサーフ 関東";
    private static final String KYUSHU = "E2E の磯 九州";

    @Autowired
    private ManageSpotsUseCase manageSpots;

    @Autowired
    private FindSpotsUseCase findSpots;

    private SpotId hokkaidoId;
    private SpotId kantoId;

    @BeforeEach
    void registerSpots() {
        hokkaidoId = manageSpots.register(
                new SpotDraft(HOKKAIDO, new Coordinates(43.0, 141.3), SpotType.BREAKWATER, 0, null, true, null));
        kantoId = manageSpots.register(
                new SpotDraft(KANTO, new Coordinates(35.3, 139.6), SpotType.SURF, 180, null, true, null));
        manageSpots.register(
                new SpotDraft(KYUSHU, new Coordinates(33.6, 130.4), SpotType.ROCKY, 270, null, false, null));
    }

    @Test
    void 全マーカーが地図に収まりポップアップに名前と種別と方位と編集へのリンクが出る() {
        Locator map = openList(3);

        // すべてのマーカーが地図の表示範囲に収まる（要件 4.2）
        Locator markers = map.locator("img.leaflet-marker-icon");
        PlaywrightAssertions.assertThat(markers).hasCount(3);
        BoundingBox mapBox = map.boundingBox();
        for (Locator marker : markers.all()) {
            PlaywrightAssertions.assertThat(marker).isVisible();
            BoundingBox icon = marker.boundingBox();
            assertThat(icon.x).isGreaterThanOrEqualTo(mapBox.x);
            assertThat(icon.y).isGreaterThanOrEqualTo(mapBox.y);
            assertThat(icon.x + icon.width).isLessThanOrEqualTo(mapBox.x + mapBox.width);
            assertThat(icon.y + icon.height).isLessThanOrEqualTo(mapBox.y + mapBox.height);
        }

        // マーカーを選ぶと、名前・種別・方位・編集へのリンクが出る（要件 4.3）
        map.locator("img.leaflet-marker-icon[title=\"" + KANTO + "\"]").click();
        Locator popup = map.locator(".leaflet-popup .spot-popup");
        PlaywrightAssertions.assertThat(popup).isVisible();
        PlaywrightAssertions.assertThat(popup.locator(".spot-popup-name")).hasText(KANTO);
        PlaywrightAssertions.assertThat(popup.locator(".spot-popup-type")).hasText("サーフ");
        PlaywrightAssertions.assertThat(popup.locator(".spot-popup-bearing")).hasText("海側の方位 180°");
        Locator edit = popup.getByRole(AriaRole.LINK, new Locator.GetByRoleOptions().setName("編集する"));
        PlaywrightAssertions.assertThat(edit).isVisible();

        // 編集へのリンクで、その釣り場の編集画面へ移る
        edit.click();
        page.waitForURL(Pattern.compile(".*/spots/" + kantoId.value() + "/edit$"));
        PlaywrightAssertions.assertThat(page.locator("#name")).hasValue(KANTO);

        assertThat(blockedRequests()).isEmpty();
    }

    @Test
    void 比較対象を切り替えるとページを読み直さずにその欄だけが変わり保存される() {
        openList(3);
        page.evaluate("() => { window.__notReloaded = true; }");

        Locator cell = page.locator("#comparison-target-" + hokkaidoId.value());
        Locator checkbox = cell.locator("input[type=checkbox]");
        PlaywrightAssertions.assertThat(checkbox).isChecked();
        PlaywrightAssertions.assertThat(cell).containsText("はい");
        assertThat(checkbox.getAttribute("aria-label")).contains(HOKKAIDO);

        // 切り替えると PUT が送られ、欄だけが差し替わる（要件 4.5）
        Response response = page.waitForResponse(
                r -> "PUT".equals(r.request().method()) && r.url().endsWith("/comparison-target"), checkbox::click);
        assertThat(response.status()).isEqualTo(200);
        PlaywrightAssertions.assertThat(cell).containsText("いいえ");
        PlaywrightAssertions.assertThat(cell.locator("input[type=checkbox]"))
                .not()
                .isChecked();

        // ページは読み直されていない
        assertThat(page.evaluate("() => window.__notReloaded === true")).isEqualTo(true);
        assertThat(page.url()).endsWith("/spots");
        // ほかの行は変わらない
        PlaywrightAssertions.assertThat(page.locator("#comparison-target-" + kantoId.value()))
                .containsText("はい");

        // 保存されている
        assertThat(findSpots.findById(hokkaidoId).orElseThrow().comparisonTarget())
                .isFalse();

        // 差し替えた欄から、もう一度切り替えられる
        page.waitForResponse(
                r -> "PUT".equals(r.request().method()) && r.url().endsWith("/comparison-target"),
                () -> cell.locator("input[type=checkbox]").click());
        PlaywrightAssertions.assertThat(cell).containsText("はい");
        PlaywrightAssertions.assertThat(cell.locator("input[type=checkbox]")).isChecked();
        assertThat(findSpots.findById(hokkaidoId).orElseThrow().comparisonTarget())
                .isTrue();
        assertThat(page.evaluate("() => window.__notReloaded === true")).isEqualTo(true);

        // 読み直しても、保存した状態で表示される
        page.reload();
        PlaywrightAssertions.assertThat(page.locator("#comparison-target-" + hokkaidoId.value() + " input"))
                .isChecked();

        assertThat(blockedRequests()).isEmpty();
    }

    @Test
    void 削除の確認を取り消すと何も変わらず同意すると一覧と地図から消える() {
        Locator map = openList(3);
        List<String> deleteRequests = new CopyOnWriteArrayList<>();
        page.onRequest((Request request) -> {
            if ("DELETE".equals(request.method())) {
                deleteRequests.add(request.url());
            }
        });

        Locator row = page.locator("table.spots tbody tr").filter(new Locator.FilterOptions().setHasText(KANTO));
        Locator deleteButton = row.locator("button.spot-delete");

        // 削除を選ぶと、名前を含む確認が出る。取り消すと何も送らず、表示も変わらない（要件 6.1、6.3）
        AtomicReference<String> message = new AtomicReference<>();
        page.onceDialog(dialog -> {
            message.set(dialog.message());
            dialog.dismiss();
        });
        deleteButton.click();
        assertThat(message.get()).isEqualTo("「" + KANTO + "」を削除します。よろしいですか？");
        assertThat(deleteRequests).isEmpty();
        PlaywrightAssertions.assertThat(row).hasCount(1);
        PlaywrightAssertions.assertThat(page.locator("table.spots tbody tr")).hasCount(3);
        PlaywrightAssertions.assertThat(map).hasAttribute("data-marker-count", "3");
        assertThat(page.url()).endsWith("/spots");
        assertThat(findSpots.findById(kantoId)).isPresent();

        // 同意すると削除され、一覧と地図から消える（要件 6.2）
        page.onceDialog(dialog -> dialog.accept());
        deleteButton.click();
        page.waitForURL(Pattern.compile(".*/spots\\?notice=deleted$"));
        assertThat(deleteRequests)
                .singleElement()
                .satisfies(url -> assertThat(url).endsWith("/spots/" + kantoId.value()));
        PlaywrightAssertions.assertThat(page.locator("p.notice")).hasText("削除しました");
        Locator mapAfter = page.locator("#spot-list-map[data-map-ready=\"true\"]");
        PlaywrightAssertions.assertThat(mapAfter).hasAttribute("data-marker-count", "2");
        PlaywrightAssertions.assertThat(page.locator("table.spots tbody tr")).hasCount(2);
        PlaywrightAssertions.assertThat(page.locator("table.spots")).not().containsText(KANTO);
        PlaywrightAssertions.assertThat(mapAfter.locator("img.leaflet-marker-icon[title=\"" + KANTO + "\"]"))
                .hasCount(0);
        PlaywrightAssertions.assertThat(mapAfter.locator("img.leaflet-marker-icon"))
                .hasCount(2);
        assertThat(findSpots.findById(kantoId)).isEmpty();

        assertThat(blockedRequests()).isEmpty();
    }

    /** 一覧を開き、地図にマーカーが置かれるのを待つ。 */
    private Locator openList(int expectedMarkers) {
        open("/spots");
        Locator map = page.locator("#spot-list-map[data-map-ready=\"true\"]");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-marker-count", String.valueOf(expectedMarkers));
        map.scrollIntoViewIfNeeded();
        return map;
    }
}
