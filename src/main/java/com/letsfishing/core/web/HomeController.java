package com.letsfishing.core.web;

import com.letsfishing.core.config.LetsFishingWebProperties;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

/**
 * トップページ。設定した遷移先（既定は釣り場の一覧）へリダイレクトする。
 *
 * <p>遷移先はパスの設定だけで決め、機能モジュールの型には依存しない。リダイレクトは相対 URL にする（{@code server.tomcat.use-relative-redirects}）。
 */
@Controller
class HomeController {

    private final LetsFishingWebProperties properties;

    HomeController(LetsFishingWebProperties properties) {
        this.properties = properties;
    }

    @GetMapping("/")
    String home() {
        return "redirect:" + properties.homePath();
    }
}
