package com.letsfishing.spots;

import com.letsfishing.core.BusinessException;

/** 指定した識別子の釣り場がない。 */
public final class SpotNotFoundException extends BusinessException {

    public SpotNotFoundException(SpotId id) {
        super("spots.not-found", "spot not found: " + id.value());
    }
}
