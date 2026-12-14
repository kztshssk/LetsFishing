package com.letsfishing.core.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.TestcontainersConfiguration;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseBody;

/**
 * 存在しない画面と想定外の失敗の画面の検査（要件 8.9、steering の error-handling.md「画面への出し方」「ログ」）。
 *
 * <p>存在しない URL の 404 はサーブレットコンテナのエラーの転送（Spring Boot の {@code BasicErrorController}）で描かれ、MockMvc
 * では再現できないため、実際のサーバーを起動して HTTP で確かめる。
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@Import({TestcontainersConfiguration.class, ErrorPagesTest.FailingPages.class})
@ExtendWith(OutputCaptureExtension.class)
class ErrorPagesTest {

    /** 例外のメッセージ。画面に出てはならない。 */
    static final String SECRET_DETAIL = "secret-detail-must-not-leak";

    private static final Pattern REQUEST_ID_IN_PAGE = Pattern.compile("<code class=\"request-id\">([^<]+)</code>");

    @LocalServerPort
    int port;

    private final HttpClient http = HttpClient.newHttpClient();

    @Test
    void 存在しないURLは共通レイアウトの中にページが見つからない案内とトップへの導線を出す() throws Exception {
        HttpResponse<String> response = get("/no-such-page", false, null);

        assertThat(response.statusCode()).isEqualTo(404);
        assertThat(response.body())
                .containsSubsequence(
                        "<header class=\"site-header\">",
                        "<a class=\"site-name\" href=\"/\">LetsFishing</a>",
                        "</header>",
                        "<main",
                        "ページが見つかりません",
                        "href=\"/\"",
                        "</main>",
                        "<footer",
                        "© OpenStreetMap contributors",
                        "Weather data by Open-Meteo.com",
                        "出典：気象庁ホームページ（潮位表）を加工して作成",
                        "</footer>")
                .doesNotContain("Whitelabel");
    }

    @Test
    void 想定外の例外は共通レイアウトの5xx画面で一般的なメッセージと要求IDだけを出す() throws Exception {
        HttpResponse<String> response = get("/test/failing", false, null);

        assertThat(response.statusCode()).isEqualTo(500);
        assertThat(response.body())
                .containsSubsequence(
                        "<header class=\"site-header\">",
                        "<main",
                        "処理できませんでした",
                        "<code class=\"request-id\">",
                        "</main>",
                        "<footer",
                        "© OpenStreetMap contributors",
                        "</footer>")
                .doesNotContain(SECRET_DETAIL)
                .doesNotContain("IllegalStateException")
                .doesNotContain("at com.letsfishing");
        assertThat(requestIdIn(response.body())).isNotBlank();
    }

    @Test
    void htmxの要求で想定外の例外が起きたらエラーの部分HTMLだけを返す() throws Exception {
        HttpResponse<String> response = get("/test/failing", true, null);

        assertThat(response.statusCode()).isEqualTo(500);
        assertThat(response.body().strip())
                .startsWith("<div class=\"error-panel\"")
                .contains("処理できませんでした")
                .contains("<code class=\"request-id\">")
                .contains("data-core-reload")
                .doesNotContain("<html")
                .doesNotContain("<footer")
                .doesNotContain(SECRET_DETAIL);
    }

    @Test
    void ALBの追跡IDをエラー画面の要求IDに出す() throws Exception {
        HttpResponse<String> response = get("/test/failing", false, "Root=1-67891233-abcdef012345678912345678");

        assertThat(response.statusCode()).isEqualTo(500);
        assertThat(requestIdIn(response.body())).isEqualTo("Root=1-67891233-abcdef012345678912345678");
    }

    @Test
    void 想定外の例外はERRORのログをスタックトレース付きで1回だけ出す(CapturedOutput output) throws Exception {
        get("/test/failing", false, "Root=1-log-once");

        String log = output.getAll();
        assertThat(log).contains("ERROR").contains("java.lang.IllegalStateException: " + SECRET_DETAIL);
        assertThat(log.split(Pattern.quote("java.lang.IllegalStateException: " + SECRET_DETAIL), -1))
                .hasSize(2);
    }

    @Test
    void SpringMVCの4xxの例外は500にせず既定の処理に任せる() throws Exception {
        HttpRequest request = HttpRequest.newBuilder(uri("/test/failing"))
                .header("Accept", "text/html")
                .POST(HttpRequest.BodyPublishers.noBody())
                .build();

        HttpResponse<String> response = http.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));

        assertThat(response.statusCode()).isEqualTo(405);
    }

    @Test
    void 型の合わない要求の値は500にせず共通レイアウトの400の画面を出しERRORのログを出さない(CapturedOutput output) throws Exception {
        HttpResponse<String> response = get("/test/number?value=abc", false, null);

        assertBadRequestPage(response);
        assertThat(output.getAll()).doesNotContain("ERROR");
    }

    @Test
    void UTF8として読めないフォームの値は500にせず400の画面を出す(CapturedOutput output) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(uri("/test/echo"))
                .header("Accept", "text/html")
                .header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
                .POST(HttpRequest.BodyPublishers.ofString("value=%FF%FE"))
                .build();

        HttpResponse<String> response = http.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));

        assertBadRequestPage(response);
        assertThat(output.getAll()).doesNotContain("ERROR");
    }

    @Test
    void 必須の値がない要求も既定の処理の400を共通レイアウトの画面で出す() throws Exception {
        HttpResponse<String> response = get("/test/number", false, null);

        assertBadRequestPage(response);
    }

    private static void assertBadRequestPage(HttpResponse<String> response) {
        assertThat(response.statusCode()).isEqualTo(400);
        assertThat(response.body())
                .containsSubsequence(
                        "<header class=\"site-header\">",
                        "<main",
                        "リクエストの内容を処理できませんでした",
                        "href=\"/\"",
                        "</main>",
                        "<footer",
                        "© OpenStreetMap contributors",
                        "</footer>")
                .doesNotContain("Whitelabel")
                .doesNotContain("Exception");
    }

    private HttpResponse<String> get(String path, boolean htmx, String traceId)
            throws IOException, InterruptedException {
        HttpRequest.Builder builder =
                HttpRequest.newBuilder(uri(path)).header("Accept", "text/html").GET();
        if (htmx) {
            builder.header("HX-Request", "true");
        }
        if (traceId != null) {
            builder.header("X-Amzn-Trace-Id", traceId);
        }
        return http.send(builder.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
    }

    private URI uri(String path) {
        return URI.create("http://localhost:" + port + path);
    }

    private static String requestIdIn(String html) {
        Matcher matcher = REQUEST_ID_IN_PAGE.matcher(html);
        assertThat(matcher.find()).as("要求 ID の表示").isTrue();
        return matcher.group(1);
    }

    /** 想定外の例外を投げるテスト用の画面。 */
    @Controller
    static class FailingPages {

        @GetMapping("/test/failing")
        String failing() {
            throw new IllegalStateException(SECRET_DETAIL);
        }

        @GetMapping("/test/number")
        @ResponseBody
        String number(@RequestParam int value) {
            return "value=" + value;
        }

        @PostMapping("/test/echo")
        @ResponseBody
        String echo(@RequestParam String value) {
            return "value=" + value;
        }
    }
}
