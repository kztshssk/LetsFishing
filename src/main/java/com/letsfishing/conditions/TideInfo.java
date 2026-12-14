package com.letsfishing.conditions;

import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 潮汐の情報。1 つの結果の潮位と満干はすべてこのソースから作る。
 *
 * @param source 潮位のソース
 * @param datum 潮位の基準面。ソースが {@link TideSource#NONE} なら null
 * @param station 選んだ（指定された）観測地点。なければ null
 * @param selection 観測地点の選ばれ方
 * @param fallbackReason 気象庁の潮位を使えなかった理由。使えたなら null
 */
@NamedInterface("query")
public record TideInfo(
        TideSource source,
        @Nullable TideDatum datum,
        @Nullable TideStationRef station,
        StationSelection selection,
        @Nullable SourceProblem fallbackReason) {}
