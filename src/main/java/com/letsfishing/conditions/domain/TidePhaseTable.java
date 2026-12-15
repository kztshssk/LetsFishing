package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TidePhase;
import java.util.List;

/**
 * 月齢と潮回りの対応表（要件 6.2、6.3）。対応表はこのクラスだけが持つ。
 *
 * <p>同じ表を {@code docs/architecture/conditions-data-format.md} の「潮回り」の節に載せている。表を変えるときは文書も同じ変更で直す
 * （単体テストで一致を確かめている）。
 */
public final class TidePhaseTable {

    /** 月齢（整数に切り捨て）0〜29 の潮回り。添字が月齢。 */
    private static final List<TidePhase> BY_MOON_AGE = List.of(
            TidePhase.OOSHIO, // 0
            TidePhase.OOSHIO, // 1
            TidePhase.OOSHIO, // 2
            TidePhase.NAKASHIO, // 3
            TidePhase.NAKASHIO, // 4
            TidePhase.NAKASHIO, // 5
            TidePhase.NAKASHIO, // 6
            TidePhase.KOSHIO, // 7
            TidePhase.KOSHIO, // 8
            TidePhase.KOSHIO, // 9
            TidePhase.NAGASHIO, // 10
            TidePhase.WAKASHIO, // 11
            TidePhase.NAKASHIO, // 12
            TidePhase.NAKASHIO, // 13
            TidePhase.OOSHIO, // 14
            TidePhase.OOSHIO, // 15
            TidePhase.OOSHIO, // 16
            TidePhase.OOSHIO, // 17
            TidePhase.NAKASHIO, // 18
            TidePhase.NAKASHIO, // 19
            TidePhase.NAKASHIO, // 20
            TidePhase.NAKASHIO, // 21
            TidePhase.KOSHIO, // 22
            TidePhase.KOSHIO, // 23
            TidePhase.KOSHIO, // 24
            TidePhase.NAGASHIO, // 25
            TidePhase.WAKASHIO, // 26
            TidePhase.NAKASHIO, // 27
            TidePhase.NAKASHIO, // 28
            TidePhase.OOSHIO); // 29

    private TidePhaseTable() {}

    /**
     * 月齢から潮回りを引く。月齢を整数に切り捨てて表で引き、29 以上は大潮とする。
     *
     * @param moonAgeDays 月齢（日）。0 以上の有限の値
     * @throws IllegalArgumentException 月齢が負、または有限の数でないとき
     */
    public static TidePhase of(double moonAgeDays) {
        if (!Double.isFinite(moonAgeDays) || moonAgeDays < 0) {
            throw new IllegalArgumentException("moonAgeDays must be a finite non-negative number: " + moonAgeDays);
        }
        int age = (int) Math.min(Math.floor(moonAgeDays), BY_MOON_AGE.size() - 1);
        return BY_MOON_AGE.get(age);
    }
}
