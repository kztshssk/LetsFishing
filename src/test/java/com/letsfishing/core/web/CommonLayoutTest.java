package com.letsfishing.core.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.config.CoreConfig;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Controller;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;
import org.springframework.util.ClassUtils;
import org.springframework.web.bind.annotation.GetMapping;

/**
 * 共通レイアウト、ナビゲーション、出典、トップページの検査（要件 8.1、8.2、8.7、8.8、8.10）。
 *
 * <p>後続の機能の画面に見立てた、テスト用の画面（{@code templates/test/*.html}）を共通レイアウトで描いて確かめる。DB は使わない。
 */
@WebMvcTest(controllers = HomeController.class)
@Import({CoreConfig.class, CommonLayoutTest.TestPages.class, CommonLayoutTest.TestNavigation.class})
class CommonLayoutTest {

    @Autowired
    MockMvcTester mvc;

    @Test
    void 共通ヘッダーにアプリ名とトップへのリンクと登録したナビゲーションを並び順で出す() {
        String html = render("/test/layout-page");

        assertThat(html)
                .contains("<html lang=\"ja\">")
                .contains("<a class=\"site-name\" href=\"/\">LetsFishing</a>")
                .containsSubsequence("<nav", "href=\"/first\">最初の画面</a>", "href=\"/second\">次の画面</a>", "</nav>");
    }

    @Test
    void 共通フッターに3つの出典をリンク付きで出す() {
        String html = render("/test/layout-page");

        assertThat(html)
                .containsSubsequence(
                        "<footer",
                        "<a href=\"https://www.openstreetmap.org/copyright\">© OpenStreetMap contributors</a>",
                        "<a href=\"https://open-meteo.com/\">Weather data by Open-Meteo.com</a>",
                        "<a href=\"https://creativecommons.org/licenses/by/4.0/\">CC BY 4.0</a>",
                        "出典：気象庁ホームページ（潮位表）を加工して作成",
                        "</footer>");
    }

    @Test
    void 後続の画面の題名と本文と画面ごとのスクリプトを骨格の中に差し込む() {
        String html = render("/test/layout-page");

        assertThat(html)
                .containsSubsequence(
                        "<head>",
                        "<title>テストの画面 - LetsFishing</title>",
                        "href=\"/css/app.css\"",
                        // WebJars の版なしのパスで書き、配信時に版付きのパスへ書き換わる
                        "src=\"/webjars/htmx.org/",
                        "/dist/htmx.min.js\"",
                        // htmx の応答の扱いの共通設定は htmx の後に読み込む
                        "src=\"/js/core/htmx-setup.js\"",
                        "</head>",
                        "</header>",
                        "<main id=\"test-main\">",
                        "テストの本文",
                        "</main>",
                        "<footer",
                        "</footer>",
                        "src=\"/test-page.js\"",
                        "</body>")
                .doesNotContain("th:");
    }

    @Test
    void 画面ごとのスクリプトがない画面も同じ骨格で描ける() {
        String html = render("/test/layout-page-without-scripts");

        assertThat(html)
                .contains("<title>スクリプトなしの画面 - LetsFishing</title>")
                .contains("スクリプトのない本文")
                .contains("© OpenStreetMap contributors")
                .doesNotContain("test-page.js")
                // Leaflet と地図の共通部品は、地図のある画面だけが scripts で読み込む
                .doesNotContain("leaflet")
                .doesNotContain("base-map.js");
    }

    @Test
    void 共通のスタイルとhtmxを配信する() {
        assertThat(mvc.get().uri("/css/app.css")).hasStatusOk();
        assertThat(mvc.get().uri("/webjars/htmx.org/dist/htmx.min.js")).hasStatusOk();
        assertThat(mvc.get().uri("/js/core/htmx-setup.js")).hasStatusOk();
    }

    @Test
    void LeafletのWebJarsと地図の共通部品を配信する() {
        assertThat(mvc.get().uri("/webjars/leaflet/dist/leaflet.js")).hasStatusOk();
        assertThat(mvc.get().uri("/webjars/leaflet/dist/leaflet.css")).hasStatusOk();
        // leaflet.css が相対パスで参照する標準のマーカーなどの画像
        assertThat(mvc.get().uri("/webjars/leaflet/dist/images/marker-icon.png"))
                .hasStatusOk();

        MvcTestResult result = mvc.get().uri("/js/core/base-map.js").exchange();
        assertThat(result).hasStatusOk();
        String script = new String(result.getResponse().getContentAsByteArray(), StandardCharsets.UTF_8);
        assertThat(script)
                .contains("export function createBaseMap(")
                .contains("export function showJapan(")
                .contains("export const JAPAN_BOUNDS")
                // OSM の標準のタイル（最大ズーム 19）と出典（要件 8.3）
                .contains("\"https://tile.openstreetmap.org/{z}/{x}/{y}.png\"")
                .contains("maxZoom: 19")
                .contains("<a href=\"https://www.openstreetmap.org/copyright\">© OpenStreetMap contributors</a>")
                // 日本全体（緯度 20〜46、経度 122〜154。要件 4.4）
                .contains("[20, 122]")
                .contains("[46, 154]")
                // 表示に必要なタイルだけを取得し、先読みやオフライン保存はしない（要件 8.4）
                .doesNotContainIgnoringCase("prefetch")
                .doesNotContainIgnoringCase("offline")
                .doesNotContain("keepBuffer");
    }

    @Test
    void 通信の失敗の表示に使うエラーの部分HTMLの雛形を全画面に置く() {
        String html = render("/test/layout-page");

        assertThat(html)
                .containsSubsequence(
                        "<template id=\"core-send-error\">",
                        "<div class=\"error-panel\"",
                        "通信できませんでした",
                        "data-core-reload",
                        "</template>")
                .doesNotContain("<code class=\"request-id\">");
    }

    @Test
    void トップページは設定した遷移先へ相対パスでリダイレクトする() {
        assertThat(mvc.get().uri("/")).hasStatus(HttpStatus.FOUND).hasHeader("Location", "/spots");
    }

    @Test
    void ログインの仕組みを持たず認証なしで画面を開ける() {
        assertThat(ClassUtils.isPresent(
                        "org.springframework.security.config.annotation.web.configuration.EnableWebSecurity",
                        getClass().getClassLoader()))
                .isFalse();
        assertThat(mvc.get().uri("/test/layout-page")).hasStatusOk();
    }

    private String render(String path) {
        MvcTestResult result = mvc.get().uri(path).exchange();
        assertThat(result).hasStatusOk();
        return new String(result.getResponse().getContentAsByteArray(), StandardCharsets.UTF_8);
    }

    /** 後続の機能のモジュールに見立てて、ナビゲーションの項目を並び順とは逆の順で登録する。 */
    @TestConfiguration(proxyBeanMethods = false)
    static class TestNavigation {

        @Bean
        NavigationItem secondItem() {
            return new NavigationItem("次の画面", "/second", 20);
        }

        @Bean
        NavigationItem firstItem() {
            return new NavigationItem("最初の画面", "/first", 10);
        }
    }

    /** 共通レイアウトを使うテスト用の画面。 */
    @Controller
    static class TestPages {

        @GetMapping("/test/layout-page")
        String layoutPage() {
            return "test/layout-page";
        }

        @GetMapping("/test/layout-page-without-scripts")
        String layoutPageWithoutScripts() {
            return "test/layout-page-without-scripts";
        }
    }
}
