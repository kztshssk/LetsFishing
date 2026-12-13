package com.letsfishing.spots;

import org.springframework.modulith.NamedInterface;

/** 釣り場の種別。表示言語に依存しない識別子と、日本語の表記を持つ。 */
@NamedInterface("query")
public enum SpotType {
    BREAKWATER("breakwater", "堤防"),
    ROCKY("rocky", "磯"),
    SURF("surf", "サーフ");

    private final String id;
    private final String label;

    SpotType(String id, String label) {
        this.id = id;
        this.label = label;
    }

    /** 表示言語に依存しない識別子。 */
    public String id() {
        return id;
    }

    /** 日本語の表記。 */
    public String label() {
        return label;
    }
}
