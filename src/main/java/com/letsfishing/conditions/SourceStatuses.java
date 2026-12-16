package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/**
 * ソースごとの取得状態。
 *
 * @param weather 気象
 * @param waves 波
 * @param tide 潮汐
 */
@NamedInterface("query")
public record SourceStatuses(SourceStatus weather, SourceStatus waves, SourceStatus tide) {}
