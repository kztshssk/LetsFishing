package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 潮回り。月齢との対応は {@code docs/architecture/conditions-data-format.md} に示す。 */
@NamedInterface("query")
public enum TidePhase {
    OOSHIO("大潮"),
    NAKASHIO("中潮"),
    KOSHIO("小潮"),
    NAGASHIO("長潮"),
    WAKASHIO("若潮");

    private final String label;

    TidePhase(String label) {
        this.label = label;
    }

    /** 日本語の表記。 */
    public String label() {
        return label;
    }
}
