package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideStationRef;
import java.time.ZonedDateTime;
import java.util.List;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * 潮汐の材料（観測地点と潮位表）。潮位表の取得の方針（application の {@code TideTableSource}）が返し、{@link ConditionsAssembler} が受け取る。
 *
 * <p>domain は application に依存できないので、design が application に置くこの型を domain に置く。
 *
 * @param station 選んだ（指定された）観測地点。なければ null
 * @param selection 観測地点の選ばれ方
 * @param years 期間に必要な年のうち、得られた潮位表の解析結果
 * @param unavailableReason 潮位表を得られなかった理由（地点がない、掲載なし、取得の失敗など）。なければ null
 * @param fetchedAt 潮位表の取得時刻。潮位表がなければ null
 */
public record TideTableResult(
        @Nullable TideStationRef station,
        StationSelection selection,
        List<TideTableYear> years,
        @Nullable SourceProblem unavailableReason,
        @Nullable ZonedDateTime fetchedAt) {

    public TideTableResult {
        Objects.requireNonNull(selection, "selection must not be null");
        years = List.copyOf(years);
    }
}
