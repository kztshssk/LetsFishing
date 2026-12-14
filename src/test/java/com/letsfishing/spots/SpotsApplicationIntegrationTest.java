package com.letsfishing.spots;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.TestcontainersConfiguration;
import com.letsfishing.core.Coordinates;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.aop.framework.Advised;
import org.springframework.aop.support.AopUtils;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;
import org.springframework.transaction.interceptor.TransactionInterceptor;

/**
 * spots をアプリ全体として組み立てて確かめる（要件 4.6、7.1〜7.7、8.1、8.2、8.10）。
 *
 * <p>Testcontainers の PostgreSQL 17 でアプリのコンテキストを丸ごと起動し、Bean の組み立て、共通レイアウト、画面から DB までの往復を見る。
 */
@SpringBootTest
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
class SpotsApplicationIntegrationTest {

    @Autowired
    MockMvcTester mvc;

    @Autowired
    ManageSpotsUseCase manageSpots;

    @Autowired
    FindSpotsUseCase findSpots;

    @Autowired
    JdbcTemplate jdbcTemplate;

    @BeforeEach
    void clean() {
        jdbcTemplate.update("DELETE FROM spot");
    }

    // --- 組み立て ---

    @Test
    void 書き込みのユースケースのBeanにはトランザクションの代理が付いている() {
        assertThat(AopUtils.isAopProxy(manageSpots)).isTrue();
        assertThat(((Advised) manageSpots).getAdvisors())
                .anySatisfy(advisor -> assertThat(advisor.getAdvice()).isInstanceOf(TransactionInterceptor.class));
    }

    // --- 共通レイアウト（8.1、8.2、8.10） ---

    @Test
    void 一覧画面に共通ヘッダーの釣り場へのリンクと3つの出典を出す() {
        assertCommonLayout(getOk("/spots"));
    }

    @Test
    void 新規登録画面に共通ヘッダーの釣り場へのリンクと3つの出典を出す() {
        assertCommonLayout(getOk("/spots/new"));
    }

    @Test
    void 編集画面に共通ヘッダーの釣り場へのリンクと3つの出典を出す() {
        SpotId id = manageSpots.register(draft("城ヶ島の堤防"));

        String html = getOk("/spots/" + id.value() + "/edit");

        assertCommonLayout(html);
        assertThat(html).contains("城ヶ島の堤防");
    }

    // --- 画面から DB までの往復（4.6） ---

    @Test
    void 画面から登録した釣り場を次に一覧を開いた利用者が見られる() {
        MvcTestResult saved = mvc.post()
                .uri("/spots")
                .param("name", "真鶴の磯")
                .param("latitude", "35.15")
                .param("longitude", "139.14")
                .param("type", "ROCKY")
                .param("seawardBearingDeg", "135")
                .param("comparisonTarget", "true")
                .exchange();

        assertThat(saved).hasStatus(HttpStatus.SEE_OTHER).hasHeader("Location", "/spots");
        assertThat(getOk("/spots")).contains("真鶴の磯");
        assertThat(findSpots.findAll()).extracting(SpotView::name).containsExactly("真鶴の磯");
    }

    // --- 他機能への提供（7.x） ---

    @Test
    void 読み取りのユースケースは変更できない一覧と存在しない識別子の該当なしを返す() {
        manageSpots.register(draft("城ヶ島の堤防"));

        List<SpotView> all = findSpots.findAll();

        assertThat(all).hasSize(1);
        assertThatThrownBy(() -> all.add(all.getFirst())).isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(() -> findSpots.findComparisonTargets().clear())
                .isInstanceOf(UnsupportedOperationException.class);
        assertThat(findSpots.findById(new SpotId(UUID.randomUUID()))).isEmpty();
    }

    private String getOk(String uri) {
        MvcTestResult result = mvc.get().uri(uri).exchange();
        assertThat(result).hasStatusOk();
        return new String(result.getResponse().getContentAsByteArray(), StandardCharsets.UTF_8);
    }

    private static void assertCommonLayout(String html) {
        assertThat(html)
                .containsSubsequence("<header", "<nav", "<a href=\"/spots\">釣り場</a>", "</nav>", "</header>")
                .containsSubsequence(
                        "<footer",
                        "<a href=\"https://www.openstreetmap.org/copyright\">© OpenStreetMap contributors</a>",
                        "<a href=\"https://open-meteo.com/\">Weather data by Open-Meteo.com</a>",
                        "<a href=\"https://creativecommons.org/licenses/by/4.0/\">CC BY 4.0</a>",
                        "出典：気象庁ホームページ（潮位表）を加工して作成",
                        "</footer>");
    }

    private static SpotDraft draft(String name) {
        return new SpotDraft(name, new Coordinates(35.13, 139.62), SpotType.BREAKWATER, 180, null, true, null);
    }
}
