package com.letsfishing.spots;

import java.util.Objects;
import java.util.UUID;
import org.springframework.modulith.NamedInterface;

/** 釣り場の識別子。 */
@NamedInterface("query")
public record SpotId(UUID value) {

    public SpotId {
        Objects.requireNonNull(value, "value must not be null");
    }

    /** 新しい識別子を作る。 */
    public static SpotId generate() {
        return new SpotId(UUID.randomUUID());
    }

    /**
     * UUID の文字列から識別子を読み取る。
     *
     * @throws IllegalArgumentException 形式が誤っている
     */
    public static SpotId parse(String text) {
        if (text == null) {
            throw new IllegalArgumentException("spot id must not be null");
        }
        try {
            return new SpotId(UUID.fromString(text));
        } catch (IllegalArgumentException e) {
            throw new IllegalArgumentException("invalid spot id: " + text, e);
        }
    }
}
