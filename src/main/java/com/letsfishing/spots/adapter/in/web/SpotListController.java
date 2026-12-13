package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.SpotView;
import java.util.List;
import org.jspecify.annotations.Nullable;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import tools.jackson.databind.json.JsonMapper;

/**
 * 釣り場の一覧と地図の画面（要件 4.1、4.4、4.6）。
 *
 * <p>要求のたびに {@link FindSpotsUseCase#findAll()} を呼び、名前順の結果をそのまま表と地図のマーカーにする。
 */
@Controller
class SpotListController {

    private final FindSpotsUseCase findSpots;
    private final JsonMapper jsonMapper;

    SpotListController(FindSpotsUseCase findSpots, JsonMapper jsonMapper) {
        this.findSpots = findSpots;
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
}
