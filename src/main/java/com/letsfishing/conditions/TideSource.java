package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 潮位のソース。 */
@NamedInterface("query")
public enum TideSource {
    /** 気象庁の潮位表。 */
    JMA_TIDE_TABLE,
    /** Open-Meteo の海面高度（代替）。 */
    OPEN_METEO_SEA_LEVEL,
    /** 潮位なし。 */
    NONE
}
