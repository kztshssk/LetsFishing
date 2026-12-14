package com.letsfishing.conditions;

import java.time.ZonedDateTime;
import org.jspecify.annotations.Nullable;
import org.springframework.modulith.NamedInterface;

/**
 * 1 ソースの取得状態。
 *
 * @param state 正常・欠損・代替
 * @param fetchedAt 使ったデータの取得時刻。データがなければ null
 * @param stale 保存期間切れの古いデータなら true
 * @param problem 欠損・代替・古いデータの理由。なければ null
 */
@NamedInterface("query")
public record SourceStatus(
        SourceState state,
        @Nullable ZonedDateTime fetchedAt,
        boolean stale,
        @Nullable SourceProblem problem) {}
