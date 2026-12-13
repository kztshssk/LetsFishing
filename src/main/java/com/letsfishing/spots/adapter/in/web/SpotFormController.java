package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.FindSpotsUseCase;
import com.letsfishing.spots.ManageSpotsUseCase;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotNotFoundException;
import com.letsfishing.spots.SpotStorageException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import jakarta.validation.Valid;
import java.beans.PropertyEditorSupport;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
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
import org.springframework.web.servlet.ModelAndView;
import org.springframework.web.servlet.view.RedirectView;

/**
 * 釣り場の新規・編集のフォームの表示、入力の検証、保存（要件 1.3〜1.8、2.1〜2.9、3.2、5.1〜5.4）。
 *
 * <p>業務判断を持たない。項目の検証は {@link SpotForm} の Bean Validation、名前の重複は {@link ManageSpotsUseCase#isNameAvailable}
 * に任せる。入力の誤りがあるときも重複を問い合わせ、重複を含むすべての項目のエラーを 422 で、入力した値を保ったまま再表示する（2.9）。
 *
 * <p>保存に成功したら一覧へ {@code 303 See Other} で相対リダイレクトする。保存のときの重複（確認と保存の間に別の利用者が同じ名前で保存したとき）は
 * 名前欄のエラーとして 422 で、保存先の障害は ERROR を1回記録して「保存できませんでした」と 503 で、どちらも入力した値を保ったまま再表示する（1.8）。
 * 保存先の障害は共通のハンドラに任せない（research.md「保存の失敗（1.8）はフォームを再表示する」）。
 *
 * <p>対象がないときと識別子が読めないときの 404 は {@link SpotWebExceptionHandler} が返す（5.4）。
 */
@Controller
class SpotFormController {

    static final String FORM_VIEW = "spots/form";

    static final String FORM_ATTRIBUTE = "spotForm";

    /** 保存先の障害で保存できなかったことをフォームに示すモデルの属性。 */
    static final String SAVE_FAILED_ATTRIBUTE = "saveFailed";

    private static final String LIST_PATH = "/spots";

    private static final Logger log = LoggerFactory.getLogger(SpotFormController.class);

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
    ModelAndView register(@Valid @ModelAttribute(FORM_ATTRIBUTE) SpotForm form, BindingResult bindingResult) {
        if (hasInputErrors(form, bindingResult, null)) {
            return rejectInput();
        }
        try {
            manageSpots.register(form.toDraft());
        } catch (DuplicateSpotNameException e) {
            return rejectDuplicateName(bindingResult);
        } catch (SpotStorageException e) {
            return saveFailed(e);
        }
        return redirectToList();
    }

    @PostMapping("/spots/{id}")
    ModelAndView update(
            @PathVariable UUID id,
            @Valid @ModelAttribute(FORM_ATTRIBUTE) SpotForm form,
            BindingResult bindingResult,
            Model model) {
        SpotId spotId = new SpotId(id);
        if (hasInputErrors(form, bindingResult, spotId)) {
            // 削除の操作の確認ダイアログには、入力中の名前ではなく保存済みの名前を出す
            addEditTarget(model, findSpot(spotId));
            return rejectInput();
        }
        try {
            // 観測地点コードの空欄は null として渡し、上書きを解除する（5.3）。対象がなければ 404（5.4）
            manageSpots.update(spotId, form.toDraft());
        } catch (DuplicateSpotNameException e) {
            addEditTarget(model, findSpot(spotId));
            return rejectDuplicateName(bindingResult);
        } catch (SpotStorageException e) {
            // 保存先の障害のときは読み出しも失敗しうるため、保存済みの名前を問い合わせず、削除の操作を出さない
            model.addAttribute("spotId", spotId.value());
            return saveFailed(e);
        }
        return redirectToList();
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

    private static ModelAndView rejectInput() {
        return new ModelAndView(FORM_VIEW, HttpStatus.UNPROCESSABLE_CONTENT);
    }

    /** 保存のときにユースケースが知らせた名前の重複を、名前欄のエラーとして再表示する（2.2）。 */
    private static ModelAndView rejectDuplicateName(BindingResult bindingResult) {
        bindingResult.rejectValue("name", "spots.name.duplicate");
        return rejectInput();
    }

    /**
     * 保存先の障害を ERROR で1回記録し、入力した値を保ったまま 503 で再表示する（1.8）。
     *
     * <p>ログにはフォームの値（メモなど）を出さない。要求 ID は MDC に入っている。
     */
    private static ModelAndView saveFailed(SpotStorageException e) {
        log.error("Failed to save spot", e);
        ModelAndView mav = new ModelAndView(FORM_VIEW, HttpStatus.SERVICE_UNAVAILABLE);
        mav.addObject(SAVE_FAILED_ATTRIBUTE, true);
        return mav;
    }

    /** 一覧へ {@code 303 See Other} で相対リダイレクトする（PRG）。Location は {@code /spots} のままにする。 */
    private static ModelAndView redirectToList() {
        RedirectView view = new RedirectView(LIST_PATH, true);
        view.setStatusCode(HttpStatus.SEE_OTHER);
        return new ModelAndView(view);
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
