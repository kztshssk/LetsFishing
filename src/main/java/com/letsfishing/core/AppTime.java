package com.letsfishing.core;

import java.time.ZoneId;

/** アプリ全体の時刻の基準。日付と時刻はすべて Asia/Tokyo で扱う。 */
public final class AppTime {

    public static final ZoneId ZONE = ZoneId.of("Asia/Tokyo");

    private AppTime() {}
}
