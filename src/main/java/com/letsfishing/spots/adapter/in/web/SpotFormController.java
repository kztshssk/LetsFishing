package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import java.beans.PropertyEditorSupport;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.validation.BindingResult;
import org.springframework.web.bind.WebDataBinder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.InitBinder;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;

/**
 * 釣り場の新規・編集のフォームの表示と入力の検証（要件 1.4、1.5、2.1〜2.9、3.2、5.1、5.4）。
 *
 * <p>業務判断を持たない。項目の検証は {@link SpotForm} の Bean Validation、名前の重複は {@link ManageSpotsUseCase#isNameAvailable}
 * に任せる。入力の誤りがあるときも重複を問い合わせ、重複を含むすべての項目のエラーを 422 で、入力した値を保ったまま再表示する（2.9）。
 *
 * <p>対象がないときと識別子が読めないときの 404 は {@link SpotWebExceptionHandler} が返す（5.4）。
 */
@Controller
class SpotFormController {

    static final String FORM_VIEW = "spots/form";

    static final String FORM_ATTRIBUTE = "spotForm";

    private final FindSpotsUseCase findSpots;
    private final ManageSpotsUseCase manageSpots;

    SpotFormController(FindSpotsUseCase findSpots, ManageSpotsUseCase manageSpots) {
        this.findSpots = findSpots;
        this.manageSpots = manageSpots;
    }

    /**
     * 名前と観測地点コードの前後の空白を {@link String#strip()} で除き、空を未入力（null）にする。
     *
     * <p>{@code StringTrimmerEditor} は {@link String#trim()} で除くため全角スペースが残る。ドメインの {@code SpotName}・{@code
     * TideStationCode} と同じ空白の定義にそろえる（research.md「前後の空白は String.strip() で除く」）。メモは入力のまま受け取る。
     */
    @InitBinder(FORM_ATTRIBUTE)
    void initBinder(WebDataBinder binder) {
        binder.registerCustomEditor(String.class, "name", new StrippingEditor());
        binder.registerCustomEditor(String.class, "tideStationCode", new StrippingEditor());
    }

    /** 種別の選択肢。表示は日本語の表記、送る値は列挙の名前にする（要件 1.4）。 */
    @ModelAttribute("spotTypes")
    SpotType[] spotTypes() {
        return SpotType.values();
    }

    @GetMapping("/spots/new")
    String newForm(Model model) {
        model.addAttribute(FORM_ATTRIBUTE, SpotForm.forNew());
        return FORM_VIEW;
    }

    @GetMapping("/spots/{id}/edit")
    String editForm(@PathVariable UUID id, Model model) {
        SpotView spot = findSpot(new SpotId(id));
        model.addAttribute(FORM_ATTRIBUTE, SpotForm.from(spot));
        addEditTarget(model, spot);
        return FORM_VIEW;
    }

    @PostMapping("/spots")
    String register(
            @Valid @ModelAttribute(FORM_ATTRIBUTE) SpotForm form,
            BindingResult bindingResult,
            HttpServletResponse response) {
        if (hasInputErrors(form, bindingResult, null)) {
            return rejectInput(response);
        }
        throw new UnsupportedOperationException("Saving a new spot is not available yet");
    }

    @PostMapping("/spots/{id}")
    String update(
            @PathVariable UUID id,
            @Valid @ModelAttribute(FORM_ATTRIBUTE) SpotForm form,
            BindingResult bindingResult,
            HttpServletResponse response,
            Model model) {
        SpotId spotId = new SpotId(id);
        if (hasInputErrors(form, bindingResult, spotId)) {
            // 削除の操作の確認ダイアログには、入力中の名前ではなく保存済みの名前を出す
            addEditTarget(model, findSpot(spotId));
            return rejectInput(response);
        }
        throw new UnsupportedOperationException("Saving an existing spot is not available yet");
    }

    /**
     * 入力の誤りがあれば、名前の重複も問い合わせて名前欄のエラーに加え、true を返す。
     *
     * <p>入力の誤りがないときの重複は、保存のときにユースケースが {@code DuplicateSpotNameException} で知らせる（design.md「登録と編集の保存」）。
     */
    private boolean hasInputErrors(SpotForm form, BindingResult bindingResult, @Nullable SpotId excluding) {
        if (!bindingResult.hasErrors()) {
            return false;
        }
        String name = form.getName();
        if (name != null && !manageSpots.isNameAvailable(name, excluding)) {
            bindingResult.rejectValue("name", "spots.name.duplicate");
        }
        return true;
    }

    private static String rejectInput(HttpServletResponse response) {
        response.setStatus(HttpStatus.UNPROCESSABLE_CONTENT.value());
        return FORM_VIEW;
    }

    private SpotView findSpot(SpotId id) {
        return findSpots.findById(id).orElseThrow(() -> new SpotNotFoundException(id));
    }

    private static void addEditTarget(Model model, SpotView spot) {
        model.addAttribute("spotId", spot.id().value());
        model.addAttribute("spotName", spot.name());
    }

    /** 前後の空白を {@link String#strip()} で除き、空を null にするエディタ。 */
    private static final class StrippingEditor extends PropertyEditorSupport {

        @Override
        public void setAsText(@Nullable String text) {
            String stripped = text == null ? null : text.strip();
            setValue(stripped == null || stripped.isEmpty() ? null : stripped);
        }

        @Override
        public String getAsText() {
            Object value = getValue();
            return value == null ? "" : value.toString();
        }
    }
}
