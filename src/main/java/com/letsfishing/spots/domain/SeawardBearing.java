package com.letsfishing.spots.domain;

import com.letsfishing.spots.SpotConstraints;

/** 海側の方位（整数度）。岸から海へ向かう方向で、北 0°・時計回り。0〜359 を常に守る。 */
public record SeawardBearing(int valueDeg) {

    public SeawardBearing {
        if (valueDeg < SpotConstraints.BEARING_MIN_DEG || valueDeg > SpotConstraints.BEARING_MAX_DEG) {
            throw new IllegalArgumentException("seaward bearing must be between " + SpotConstraints.BEARING_MIN_DEG
                    + " and " + SpotConstraints.BEARING_MAX_DEG + ": " + valueDeg);
        }
    }
}
