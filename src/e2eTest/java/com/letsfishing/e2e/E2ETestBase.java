package com.letsfishing.e2e;

import com.letsfishing.TestcontainersConfiguration;
import com.microsoft.playwright.Browser;
import com.microsoft.playwright.BrowserContext;
import com.microsoft.playwright.BrowserType;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.Playwright;
import com.microsoft.playwright.Route;
import com.microsoft.playwright.options.ServiceWorkerPolicy;
import java.net.URI;
import java.util.Base64;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * E2E テストの土台（ADR-0017、steering の tech.md「テスト」）。
 *
 * <p>アプリをランダムポートと Testcontainers の PostgreSQL で起動し、ヘッドレスの Chromium で画面を開く。Playwright とブラウザはクラスごとに1つ、
 * BrowserContext と Page はテストごとに作る。
 *
 * <p>テストからネットワークに出ないように、ブラウザのすべての要求を差し止める。
 *
 * <ul>
 *   <li>テスト対象のアプリ（localhost）への要求はそのまま通す
 *   <li>OSM のタイル（{@value #OSM_TILE_HOST}）は、透明な 1x1 の PNG を返す
 *   <li>それ以外の外部への要求は中止し、{@link #blockedRequests()} に記録する
 * </ul>
 *
 * <p>テストの前に {@code spot} テーブルを空にする。
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
public abstract class E2ETestBase {

    /** OSM のタイルサーバー。 */
    protected static final String OSM_TILE_HOST = "tile.openstreetmap.org";

    /** タイルの代わりに返す、透明な 1x1 の PNG。 */
    private static final byte[] TRANSPARENT_PNG = Base64.getDecoder()
            .decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=");

    /** テスト対象のアプリとして通すホスト。 */
    private static final Set<String> APP_HOSTS = Set.of("localhost", "127.0.0.1");

    private static Playwright playwright;
    private static Browser browser;

    @LocalServerPort
    private int port;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    private BrowserContext context;

    /** テストごとの画面。 */
    protected Page page;

    private final List<String> stubbedTileRequests = new CopyOnWriteArrayList<>();
    private final List<String> blockedRequests = new CopyOnWriteArrayList<>();

    @BeforeAll
    static void launchBrowser() {
        playwright = Playwright.create();
        browser = playwright.chromium().launch(new BrowserType.LaunchOptions().setHeadless(true));
    }

    @AfterAll
    static void closeBrowser() {
        if (browser != null) {
            browser.close();
            browser = null;
        }
        if (playwright != null) {
            playwright.close();
            playwright = null;
        }
    }

    @BeforeEach
    void openPage() {
        jdbcTemplate.update("DELETE FROM spot");
        // Service Worker が要求を横取りすると差し止めが効かないので、使わせない
        context = browser.newContext(new Browser.NewContextOptions().setServiceWorkers(ServiceWorkerPolicy.BLOCK));
        context.route("**/*", this::handleRequest);
        page = context.newPage();
    }

    @AfterEach
    void closePage() {
        if (context != null) {
            context.close();
            context = null;
            page = null;
        }
    }

    private void handleRequest(Route route) {
        String url = route.request().url();
        String host;
        try {
            host = URI.create(url).getHost();
        } catch (IllegalArgumentException e) {
            // 解釈できない URL も外への要求として扱い、黙って待たせずに記録して止める
            blockedRequests.add(url);
            route.abort();
            return;
        }
        if (host != null && APP_HOSTS.contains(host)) {
            route.resume();
        } else if (OSM_TILE_HOST.equals(host)) {
            stubbedTileRequests.add(url);
            route.fulfill(new Route.FulfillOptions()
                    .setStatus(200)
                    .setContentType("image/png")
                    .setBodyBytes(TRANSPARENT_PNG));
        } else {
            blockedRequests.add(url);
            route.abort();
        }
    }

    /** アプリの画面を開く。 */
    protected void open(String path) {
        page.navigate("http://localhost:" + port + path);
    }

    /** 差し止めて空の画像を返した OSM のタイルの要求。 */
    protected List<String> stubbedTileRequests() {
        return List.copyOf(stubbedTileRequests);
    }

    /** 差し止めて中止した、アプリと OSM のタイル以外への要求。 */
    protected List<String> blockedRequests() {
        return List.copyOf(blockedRequests);
    }
}
