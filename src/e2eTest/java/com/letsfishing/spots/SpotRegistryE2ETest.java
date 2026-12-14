package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.e2e.E2ETestBase;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.assertions.PlaywrightAssertions;
import org.junit.jupiter.api.Test;

/** 釣り場の登録・一覧の画面を、ブラウザで操作して確かめる（ADR-0017、design.md「テスト戦略」の「E2E テスト」）。 */
class SpotRegistryE2ETest extends E2ETestBase {

    private static final String OSM_ATTRIBUTION = "© OpenStreetMap contributors";

    @Test
    void 一覧画面に地図とOSMの出典とフッターの3つの出典が出てネットワークに出ない() {
        open("/spots");

        Locator map = page.locator("#spot-list-map[data-map-ready=\"true\"]");
        map.waitFor();
        // タイルは差し止めた空の画像で読み込まれる（要件 8.4）
        map.locator("img.leaflet-tile-loaded").first().waitFor();

        // 地図の上の出典（要件 8.3）
        PlaywrightAssertions.assertThat(map.locator(".leaflet-control-attribution"))
                .containsText(OSM_ATTRIBUTION);

        // フッターの3つの出典（要件 8.2）
        Locator footer = page.locator("footer.site-footer");
        PlaywrightAssertions.assertThat(footer).containsText(OSM_ATTRIBUTION);
        PlaywrightAssertions.assertThat(footer).containsText("Weather data by Open-Meteo.com");
        PlaywrightAssertions.assertThat(footer).containsText("CC BY 4.0");
        PlaywrightAssertions.assertThat(footer).containsText("出典：気象庁ホームページ（潮位表）を加工して作成");

        // タイルは OSM の標準のタイルサーバーへ要求され、すべて差し止められた。ほかの外部には出ていない（要件 8.4）
        assertThat(stubbedTileRequests())
                .isNotEmpty()
                .allSatisfy(url -> assertThat(url).startsWith("https://tile.openstreetmap.org/"));
        assertThat(blockedRequests()).isEmpty();
    }
}
