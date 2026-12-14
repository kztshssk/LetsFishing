package com.letsfishing.conditions;

import java.time.ZonedDateTime;
import org.springframework.modulith.NamedInterface;

/**
 * 満潮・干潮の 1 回。
 *
 * @param time 時刻（Asia/Tokyo）
 * @param tideCm 潮位（cm）。基準面は {@link TideInfo#datum()}
 */
@NamedInterface("query")
public record TideEvent(ZonedDateTime time, double tideCm) {}
