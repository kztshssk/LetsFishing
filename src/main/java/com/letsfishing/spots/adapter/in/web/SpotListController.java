package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotView;
import java.util.List;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestParam;
import tools.jackson.databind.json.JsonMapper;

/**
 * 釣り場の一覧と地図の画面、比較対象の切り替え、削除（要件 4.1、4.4、4.5、4.6、6.1〜6.4）。
 *
 * <p>一覧は要求のたびに {@link FindSpotsUseCase#findAll()} を呼び、名前順の結果をそのまま表と地図のマーカーにする。
 *
 * <p>比較対象の切り替えは htmx の部分 HTML（{@value #TOGGLE_VIEW}）でその行の欄だけを差し替える。対象がないときと識別子が読めないときの 404 は
 * {@link SpotWebExceptionHandler} が返す。削除は確認ダイアログ（{@code hx-confirm}）のあとに届き、結果に関わらず {@code HX-Redirect}
 * で一覧へ移して告知を出す。
 */
@Controller
class SpotListController {

    private static final Logger log = LoggerFactory.getLogger(SpotListController.class);

    static final String TOGGLE_VIEW = "spots/fragments/comparison-toggle :: toggle";

    static final String HX_REDIRECT_HEADER = "HX-Redirect";

    private final FindSpotsUseCase findSpots;
    private final ManageSpotsUseCase manageSpots;
    private final JsonMapper jsonMapper;

    SpotListController(FindSpotsUseCase findSpots, ManageSpotsUseCase manageSpots, JsonMapper jsonMapper) {
        this.findSpots = findSpots;
        this.manageSpots = manageSpots;
        this.jsonMapper = jsonMapper;
    }

    @GetMapping("/spots")
    String list(@RequestParam(required = false) @Nullable String notice, Model model) {
        List<SpotView> spots = findSpots.findAll();
        List<SpotMapMarker> markers = spots.stream().map(SpotMapMarker::from).toList();
        model.addAttribute("spots", spots);
        // HTML のエスケープは Thymeleaf が属性に入れるときに行う
        model.addAttribute("spotsJson", jsonMapper.writeValueAsString(markers));
        SpotNotice.fromValue(notice).ifPresent(n -> model.addAttribute("noticeKey", n.messageKey()));
        return "spots/list";
    }

    /** 比較対象フラグを保存し、その行の欄を新しい状態で返す（要件 4.5）。 */
    @PutMapping("/spots/{id}/comparison-target")
    String changeComparisonTarget(@PathVariable UUID id, @RequestParam boolean comparisonTarget, Model model) {
        SpotView spot = manageSpots.changeComparisonTarget(new SpotId(id), comparisonTarget);
        model.addAttribute("spot", spot);
        return TOGGLE_VIEW;
    }

    /**
     * 釣り場を削除し、一覧へ移す（要件 6.2、6.4）。
     *
     * <p>対象がないとき（識別子が読めないときを含む）も、一覧を最新の内容で読み直して「見つかりませんでした」を出すため、404 にはせずに一覧へ移す。
     */
    @DeleteMapping("/spots/{id}")
    ResponseEntity<Void> delete(@PathVariable String id) {
        SpotId spotId;
        try {
            spotId = SpotId.parse(id);
        } catch (IllegalArgumentException e) {
            log.debug("Spot id to delete is not a UUID: {}", e.getMessage());
            return redirectToList(SpotNotice.NOT_FOUND);
        }
        try {
            manageSpots.delete(spotId);
        } catch (SpotNotFoundException e) {
            log.debug("Spot to delete was not found: {}", e.getMessage());
            return redirectToList(SpotNotice.NOT_FOUND);
        }
        return redirectToList(SpotNotice.DELETED);
    }

    /** htmx に画面全体で一覧へ移らせる。地図のマーカーも読み直される（要件 6.2）。 */
    private static ResponseEntity<Void> redirectToList(SpotNotice notice) {
        return ResponseEntity.ok()
                .header(HX_REDIRECT_HEADER, "/spots?notice=" + notice.value())
                .build();
    }
}
