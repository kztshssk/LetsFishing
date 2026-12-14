package com.letsfishing.spots.adapter.in.web;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.SpotConstraints;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * 新規・編集のフォームの値と入力の検証（要件 2.1、2.3〜2.8。design.md「SpotFormController と SpotForm」のフォームの項目）。
 *
 * <p>上限と範囲は公開 API の {@link SpotConstraints} を参照し、ドメインの不変条件とそろえる。名前の重複（2.2）は業務ルールなので
 * {@code ManageSpotsUseCase.isNameAvailable} で判定する。名前と観測地点コードの前後の空白は {@code SpotFormController} の
 * {@code @InitBinder} で除き、空を {@code null} にしてから検証する。
 *
 * <p>型の不一致（整数でない方位、列挙にない種別、数値でない緯度・経度）は Spring のデータバインドがエラーにし、文言は
 * {@code typeMismatch.spotForm.*} のキーで引く。入力した値はエラーの拒否値としてフォームに戻る。
 */
public class SpotForm {

    @NotNull(message = "{spots.name.required}")
    @MaxCodePoints(value = SpotConstraints.NAME_MAX_LENGTH, message = "{spots.name.too-long}")
    private @Nullable String name;

    @NotNull(message = "{spots.location.required}")
    @DecimalMin(value = SpotConstraints.LATITUDE_MIN, message = "{spots.location.out-of-japan}")
    @DecimalMax(value = SpotConstraints.LATITUDE_MAX, message = "{spots.location.out-of-japan}")
    private @Nullable Double latitude;

    @NotNull(message = "{spots.location.required}")
    @DecimalMin(value = SpotConstraints.LONGITUDE_MIN, message = "{spots.location.out-of-japan}")
    @DecimalMax(value = SpotConstraints.LONGITUDE_MAX, message = "{spots.location.out-of-japan}")
    private @Nullable Double longitude;

    @NotNull(message = "{spots.type.invalid}")
    private @Nullable SpotType type;

    @NotNull(message = "{spots.bearing.invalid}")
    @Min(value = SpotConstraints.BEARING_MIN_DEG, message = "{spots.bearing.invalid}")
    @Max(value = SpotConstraints.BEARING_MAX_DEG, message = "{spots.bearing.invalid}")
    private @Nullable Integer seawardBearingDeg;

    @MaxCodePoints(value = SpotConstraints.MEMO_MAX_LENGTH, message = "{spots.memo.too-long}")
    private @Nullable String memo;

    private boolean comparisonTarget;

    // null（未入力）は通す。@Pattern は null を有効とみなす
    @Pattern(regexp = SpotConstraints.TIDE_STATION_CODE_PATTERN, message = "{spots.tide-station-code.invalid}")
    private @Nullable String tideStationCode;

    /** 新規のフォーム。比較対象の初期値は有効にする（要件 1.5）。 */
    static SpotForm forNew() {
        SpotForm form = new SpotForm();
        form.comparisonTarget = true;
        return form;
    }

    /** 編集のフォーム。現在の値を入れる（要件 5.1）。 */
    static SpotForm from(SpotView spot) {
        SpotForm form = new SpotForm();
        form.name = spot.name();
        form.latitude = spot.location().latitude();
        form.longitude = spot.location().longitude();
        form.type = spot.type();
        form.seawardBearingDeg = spot.seawardBearingDeg();
        form.memo = spot.memo();
        form.comparisonTarget = spot.comparisonTarget();
        form.tideStationCode = spot.tideStationCode();
        return form;
    }

    /**
     * 検証を通った値を登録・編集の入力にする。
     *
     * @throws NullPointerException 必須の項目が未入力（検証を通っていない）
     */
    SpotDraft toDraft() {
        return new SpotDraft(
                Objects.requireNonNull(name, "name"),
                new Coordinates(
                        Objects.requireNonNull(latitude, "latitude"), Objects.requireNonNull(longitude, "longitude")),
                Objects.requireNonNull(type, "type"),
                Objects.requireNonNull(seawardBearingDeg, "seawardBearingDeg"),
                memo,
                comparisonTarget,
                tideStationCode);
    }

    public @Nullable String getName() {
        return name;
    }

    public void setName(@Nullable String name) {
        this.name = name;
    }

    public @Nullable Double getLatitude() {
        return latitude;
    }

    public void setLatitude(@Nullable Double latitude) {
        this.latitude = latitude;
    }

    public @Nullable Double getLongitude() {
        return longitude;
    }

    public void setLongitude(@Nullable Double longitude) {
        this.longitude = longitude;
    }

    public @Nullable SpotType getType() {
        return type;
    }

    public void setType(@Nullable SpotType type) {
        this.type = type;
    }

    public @Nullable Integer getSeawardBearingDeg() {
        return seawardBearingDeg;
    }

    public void setSeawardBearingDeg(@Nullable Integer seawardBearingDeg) {
        this.seawardBearingDeg = seawardBearingDeg;
    }

    public @Nullable String getMemo() {
        return memo;
    }

    public void setMemo(@Nullable String memo) {
        this.memo = memo;
    }

    public boolean isComparisonTarget() {
        return comparisonTarget;
    }

    public void setComparisonTarget(boolean comparisonTarget) {
        this.comparisonTarget = comparisonTarget;
    }

    public @Nullable String getTideStationCode() {
        return tideStationCode;
    }

    public void setTideStationCode(@Nullable String tideStationCode) {
        this.tideStationCode = tideStationCode;
    }
}
