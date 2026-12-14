package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 潮位の基準面。 */
@NamedInterface("query")
public enum TideDatum {
    /** 潮位表の基準面（気象庁の潮位表）。 */
    TIDE_TABLE_DATUM,
    /** 平均海面（Open-Meteo の海面高度）。 */
    MEAN_SEA_LEVEL
}
