package com.letsfishing.conditions;

import org.springframework.modulith.NamedInterface;

/** 1 ソースの取得状態の種類。 */
@NamedInterface("query")
public enum SourceState {
    /** 値を取得できた（許容期間内の古いデータを使った場合を含む）。 */
    OK,
    /** 値を取得できなかった。 */
    MISSING,
    /** 本来のソースの代わりに代替のソースを使った。 */
    FALLBACK
}
