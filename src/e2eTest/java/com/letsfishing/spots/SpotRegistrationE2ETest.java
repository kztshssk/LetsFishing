package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.e2e.E2ETestBase;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Mouse;
import com.microsoft.playwright.Response;
import com.microsoft.playwright.assertions.PlaywrightAssertions;
import com.microsoft.playwright.options.BoundingBox;
import com.microsoft.playwright.options.Position;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;

/**
 * 釣り場の登録と、地図による位置・方位の指定を、ブラウザで操作して確かめる（design.md「テスト戦略」の「E2E テスト」の新規登録・方位・入力の誤りの再表示、
 * 「地図による方位の指定（ブラウザの中）」の状態）。
 */
class SpotRegistrationE2ETest extends E2ETestBase {

    private Locator map;
    private Locator latitude;
    private Locator longitude;
    private Locator bearing;
    private Locator pickButton;

    @Test
    void 地図のクリックで位置が入りドラッグで更新され保存すると一覧に出る() {
        openNewForm();

        // 地図のクリックで緯度・経度が入り、マーカーが置かれる（要件 1.1）
        map.click();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "true");
        PlaywrightAssertions.assertThat(latitude).not().hasValue("");
        PlaywrightAssertions.assertThat(longitude).not().hasValue("");
        String clickedLatitude = latitude.inputValue();
        String clickedLongitude = longitude.inputValue();

        // マーカーのドラッグで緯度・経度が更新される（要件 1.2）
        BoundingBox icon = markerIcon().boundingBox();
        double startX = icon.x + icon.width / 2;
        double startY = icon.y + icon.height / 2;
        page.mouse().move(startX, startY);
        page.mouse().down();
        page.mouse().move(startX + 60, startY - 40, new Mouse.MoveOptions().setSteps(10));
        page.mouse().up();
        PlaywrightAssertions.assertThat(latitude).not().hasValue(clickedLatitude);
        PlaywrightAssertions.assertThat(longitude).not().hasValue(clickedLongitude);
        // 北東へ動かしたので、緯度も経度も大きくなる
        assertThat(Double.parseDouble(latitude.inputValue())).isGreaterThan(Double.parseDouble(clickedLatitude));
        assertThat(Double.parseDouble(longitude.inputValue())).isGreaterThan(Double.parseDouble(clickedLongitude));

        // 残りの項目を入れて保存すると、一覧に出る（要件 1.3）
        String name = "E2E の磯 登録";
        page.locator("#name").fill(name);
        page.locator("#type").selectOption("ROCKY");
        bearing.fill("180");
        page.locator("#spot-form button[type=submit]").click();

        page.waitForURL(Pattern.compile(".*/spots$"));
        Locator row = page.locator("table.spots tbody tr").filter(new Locator.FilterOptions().setHasText(name));
        PlaywrightAssertions.assertThat(row).hasCount(1);
        PlaywrightAssertions.assertThat(row).containsText("磯");
        PlaywrightAssertions.assertThat(row).containsText("180°");

        assertThat(blockedRequests()).isEmpty();
    }

    @Test
    void 方位の入力で矢印が変わり方位指定のモードで真南をクリックすると180前後が入る() {
        openNewForm();

        // 位置が未指定のまま方位指定を選ぶと、案内が出てモードに入らず、方位は変わらない（要件 3.5）
        bearing.fill("45");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "false");
        pickButton.click();
        PlaywrightAssertions.assertThat(page.locator("#bearing-pick-guidance")).isVisible();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-picking", "false");
        PlaywrightAssertions.assertThat(bearing).hasValue("45");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "");

        // 位置を指定すると、案内が消え、入力済みの方位の矢印が描かれる
        map.click();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "true");
        PlaywrightAssertions.assertThat(page.locator("#bearing-pick-guidance")).isHidden();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "45");

        // 数値の入力で矢印の角度が変わり、0〜359 の整数でなければ矢印は消える（要件 3.3）
        bearing.fill("90");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "90");
        bearing.fill("400");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "");

        String placedLatitude = latitude.inputValue();
        String placedLongitude = longitude.inputValue();

        // 方位指定のモードで、位置の真南の地点をクリックすると 180 前後が入り、モードを抜ける（要件 3.4）
        pickButton.click();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-picking", "true");
        Position marker = markerPositionInMap();
        map.click(new Locator.ClickOptions().setPosition(marker.x, marker.y + 150));
        PlaywrightAssertions.assertThat(map).hasAttribute("data-picking", "false");
        PlaywrightAssertions.assertThat(bearing).not().hasValue("400");
        int picked = Integer.parseInt(bearing.inputValue());
        assertThat(picked).isBetween(175, 185);
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", String.valueOf(picked));

        // 方位の指定では位置は動かない
        PlaywrightAssertions.assertThat(latitude).hasValue(placedLatitude);
        PlaywrightAssertions.assertThat(longitude).hasValue(placedLongitude);
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "true");

        assertThat(blockedRequests()).isEmpty();
    }

    @Test
    void 誤った値で保存するとマーカーと矢印が入力した位置と向きのまま残る() {
        openNewForm();

        map.click();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "true");
        bearing.fill("135");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "135");
        double enteredLatitude = Double.parseDouble(latitude.inputValue());
        double enteredLongitude = Double.parseDouble(longitude.inputValue());

        // 名前を空のまま保存する
        Response response = page.waitForResponse(
                r -> "POST".equals(r.request().method()) && r.url().endsWith("/spots"),
                () -> page.locator("#spot-form button[type=submit]").click());
        assertThat(response.status()).isEqualTo(422);

        // 入力の誤りの再表示でも、地図は入力した位置と方位で描き直される（要件 2.9）
        PlaywrightAssertions.assertThat(page.locator(".form-errors-summary")).containsText("入力に誤りがあります");
        assertThat(page.url()).endsWith("/spots");
        waitForFormMap();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "true");
        PlaywrightAssertions.assertThat(map).hasAttribute("data-arrow-deg", "135");
        PlaywrightAssertions.assertThat(markerIcon()).isVisible();
        PlaywrightAssertions.assertThat(bearing).hasValue("135");
        assertThat(Double.parseDouble(latitude.inputValue())).isEqualTo(enteredLatitude);
        assertThat(Double.parseDouble(longitude.inputValue())).isEqualTo(enteredLongitude);

        assertThat(blockedRequests()).isEmpty();
    }

    private void openNewForm() {
        open("/spots/new");
        waitForFormMap();
        PlaywrightAssertions.assertThat(map).hasAttribute("data-has-marker", "false");
        PlaywrightAssertions.assertThat(page.locator("#bearing-pick-guidance")).isHidden();
    }

    /** フォームの地図の初期化が終わるのを待つ。方位指定のボタンは初期化の最後に表示される。 */
    private void waitForFormMap() {
        map = page.locator("#spot-form-map[data-map-ready=\"true\"]");
        latitude = page.locator("#latitude");
        longitude = page.locator("#longitude");
        bearing = page.locator("#seawardBearingDeg");
        pickButton = page.locator("#bearing-pick");
        PlaywrightAssertions.assertThat(pickButton).isVisible();
        map.scrollIntoViewIfNeeded();
    }

    /** 位置のマーカー（方位の矢印は divIcon なので含まない）。 */
    private Locator markerIcon() {
        return map.locator("img.leaflet-marker-icon");
    }

    /** マーカーが指す位置（アイコンの下端の中央）の、地図の要素の中での座標。 */
    private Position markerPositionInMap() {
        BoundingBox mapBox = map.boundingBox();
        BoundingBox icon = markerIcon().boundingBox();
        return new Position(icon.x + icon.width / 2 - mapBox.x, icon.y + icon.height - mapBox.y);
    }
}
