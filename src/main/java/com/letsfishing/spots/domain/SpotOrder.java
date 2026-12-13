package com.letsfishing.spots.domain;

import java.text.Collator;
import java.util.Comparator;
import java.util.Locale;

/**
 * 釣り場の並び順。
 *
 * <p>並び順は DB の照合順序に頼らず、ここで決める（環境ごとに照合順序が違いうるため）。
 */
public final class SpotOrder {

    /**
     * 名前順。日本語の {@link Collator} で名前を比べ、同じ順位なら識別子（{@link java.util.UUID#compareTo}）で決める。
     *
     * <p>{@link Collator} はスレッドセーフであることが保証されていないので、共有せずに比較のたびに
     * {@link Collator#getInstance(Locale)} で取り出す（JDK が複製を返す）。件数は数十件の想定なので、この費用は問題にならない。
     */
    public static final Comparator<Spot> BY_NAME = SpotOrder::compareByName;

    private SpotOrder() {}

    private static int compareByName(Spot left, Spot right) {
        Collator collator = Collator.getInstance(Locale.JAPANESE);
        int byName = collator.compare(left.name().value(), right.name().value());
        if (byName != 0) {
            return byName;
        }
        return left.id().value().compareTo(right.id().value());
    }
}
