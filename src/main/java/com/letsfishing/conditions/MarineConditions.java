package com.letsfishing.conditions;

import java.util.List;
import org.springframework.modulith.NamedInterface;

/**
 * 条件データの結果。形式は {@code docs/architecture/conditions-data-format.md} で説明する。
 *
 * <p>{@code hourly} は「期間の日数 × 24」件、{@code daily} は「期間の日数」件。値がない項目は null で表す。1 つの結果の中で、潮位と満干はすべて
 * {@link TideInfo#source()} のソースから作る。リストは変更できない形で持つ。
 *
 * @param schemaVersion 結果の形式の版（{@link #SCHEMA_VERSION}）
 * @param query 要求の内容
 * @param hourly 期間内の各日 0〜23 時の値。時刻の昇順
 * @param daily 期間内の各日の値。日付の昇順
 * @param statuses 気象・波・潮汐の取得状態
 * @param waveGrid 波の格子点
 * @param tide 潮汐の情報（ソース、基準面、観測地点）
 * @param attributions この結果の作成に使ったソースの出典
 */
@NamedInterface("query")
public record MarineConditions(
        String schemaVersion,
        ConditionsQuery query,
        List<HourlyConditions> hourly,
        List<DailyConditions> daily,
        SourceStatuses statuses,
        WaveGrid waveGrid,
        TideInfo tide,
        List<Attribution> attributions) {

    /** 結果の形式の版。形・単位・値なしの表し方を変えるときに上げる。 */
    public static final String SCHEMA_VERSION = "1";

    public MarineConditions {
        hourly = List.copyOf(hourly);
        daily = List.copyOf(daily);
        attributions = List.copyOf(attributions);
    }
}
