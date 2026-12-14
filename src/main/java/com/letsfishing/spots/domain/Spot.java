package com.letsfishing.spots.domain;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.SpotConstraints;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.SpotView;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * 釣り場の集約。
 *
 * <p>生成の経路を 2 つに分け、検査する範囲を変える。
 *
 * <ul>
 *   <li>{@link #register(SpotId, SpotDraft)}、{@link #revise(SpotDraft)}（登録・編集）: 構造上の制約に加え、業務ルール（名前 1〜50 文字、位置が日本周辺、メモ 1000 文字以下、観測地点コードの形式）を検査する
 *   <li>{@link #restore}（DB からの読み出し）: 構造上の制約（DB の制約と同じ範囲）だけを検査する。業務ルールを後で狭めても、保存済みの行が読めなくならないようにするため
 * </ul>
 *
 * <p>正規の構築子は構造上の制約だけを守る。違反は {@link IllegalArgumentException} にする。
 *
 * @param memo メモ。なければ null
 * @param tideStationCode 潮位観測地点コードの上書き。なければ null
 */
public record Spot(
        SpotId id,
        SpotName name,
        Coordinates location,
        SpotType type,
        SeawardBearing seawardBearing,
        @Nullable String memo,
        boolean comparisonTarget,
        @Nullable TideStationCode tideStationCode) {

    private static final double LATITUDE_MIN = Double.parseDouble(SpotConstraints.LATITUDE_MIN);
    private static final double LATITUDE_MAX = Double.parseDouble(SpotConstraints.LATITUDE_MAX);
    private static final double LONGITUDE_MIN = Double.parseDouble(SpotConstraints.LONGITUDE_MIN);
    private static final double LONGITUDE_MAX = Double.parseDouble(SpotConstraints.LONGITUDE_MAX);

    public Spot {
        requireNonNull(id, "id");
        requireNonNull(name, "name");
        requireNonNull(location, "location");
        requireNonNull(type, "type");
        requireNonNull(seawardBearing, "seawardBearing");
    }

    /**
     * 登録の入力から新しい釣り場を作る。業務ルールを検査し、値を正規化する。
     *
     * @throws IllegalArgumentException 業務ルールか構造上の制約に違反する
     */
    public static Spot register(SpotId id, SpotDraft draft) {
        requireNonNull(id, "id");
        requireNonNull(draft, "draft");
        return new Spot(
                id,
                SpotName.of(draft.name()),
                requireWithinJapan(draft.location()),
                draft.type(),
                new SeawardBearing(draft.seawardBearingDeg()),
                normalizeMemo(draft.memo()),
                draft.comparisonTarget(),
                normalizeTideStationCode(draft.tideStationCode()));
    }

    /**
     * 編集の入力で内容を置き換えた釣り場を返す。識別子は変えない。業務ルールを検査する。
     *
     * @throws IllegalArgumentException 業務ルールか構造上の制約に違反する
     */
    public Spot revise(SpotDraft draft) {
        return register(id, draft);
    }

    /**
     * 保存済みの値から釣り場を復元する。構造上の制約だけを検査し、業務ルール（日本周辺の範囲、文字数の上限）は検査しない。
     *
     * @param spotType {@link SpotType} の定数名
     * @throws IllegalArgumentException 構造上の制約に違反する
     */
    public static Spot restore(
            UUID id,
            String name,
            double latitude,
            double longitude,
            String spotType,
            int seawardBearingDeg,
            @Nullable String memo,
            boolean comparisonTarget,
            @Nullable String tideStationCode) {
        requireNonNull(id, "id");
        requireNonNull(spotType, "spotType");
        return new Spot(
                new SpotId(id),
                SpotName.restore(name),
                new Coordinates(latitude, longitude),
                SpotType.valueOf(spotType),
                new SeawardBearing(seawardBearingDeg),
                memo,
                comparisonTarget,
                tideStationCode == null ? null : TideStationCode.restore(tideStationCode));
    }

    /** 比較対象かどうかだけを変えた釣り場を返す。業務ルールは再検査しない。 */
    public Spot withComparisonTarget(boolean newComparisonTarget) {
        return new Spot(id, name, location, type, seawardBearing, memo, newComparisonTarget, tideStationCode);
    }

    /** 読み取り結果に変える。 */
    public SpotView toView() {
        return new SpotView(
                id,
                name.value(),
                location,
                type,
                seawardBearing.valueDeg(),
                memo,
                comparisonTarget,
                tideStationCode == null ? null : tideStationCode.value());
    }

    private static Coordinates requireWithinJapan(Coordinates location) {
        requireNonNull(location, "location");
        double latitude = location.latitude();
        double longitude = location.longitude();
        if (latitude < LATITUDE_MIN || latitude > LATITUDE_MAX) {
            throw new IllegalArgumentException(
                    "latitude must be between " + LATITUDE_MIN + " and " + LATITUDE_MAX + ": " + latitude);
        }
        if (longitude < LONGITUDE_MIN || longitude > LONGITUDE_MAX) {
            throw new IllegalArgumentException(
                    "longitude must be between " + LONGITUDE_MIN + " and " + LONGITUDE_MAX + ": " + longitude);
        }
        return location;
    }

    /** 空白だけのメモはなしにする。それ以外は前後の空白も含めてそのまま残し、文字数（コードポイント）の上限を検査する。 */
    private static @Nullable String normalizeMemo(@Nullable String memo) {
        if (memo == null || memo.isBlank()) {
            return null;
        }
        int length = memo.codePointCount(0, memo.length());
        if (length > SpotConstraints.MEMO_MAX_LENGTH) {
            throw new IllegalArgumentException(
                    "memo must be at most " + SpotConstraints.MEMO_MAX_LENGTH + " characters: " + length);
        }
        return memo;
    }

    /** 空白だけのコードは上書きなし（null）にする。 */
    private static @Nullable TideStationCode normalizeTideStationCode(@Nullable String code) {
        if (code == null || code.isBlank()) {
            return null;
        }
        return TideStationCode.of(code);
    }

    private static void requireNonNull(@Nullable Object value, String field) {
        if (value == null) {
            throw new IllegalArgumentException(field + " must not be null");
        }
    }
}
