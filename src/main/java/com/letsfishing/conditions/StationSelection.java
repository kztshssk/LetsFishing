package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 潮位観測地点の選ばれ方。 */
@NamedInterface("query")
public enum StationSelection {
    /** 要求で指定された地点。 */
    SPECIFIED,
    /** 指定座標の最寄りの地点。 */
    NEAREST,
    /** 地点なし。 */
    NONE
}
