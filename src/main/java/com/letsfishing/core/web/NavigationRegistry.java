package com.letsfishing.core.web;

import java.util.Comparator;
import java.util.List;

/**
 * 各モジュールが登録した {@link NavigationItem} を並び順に集めたもの。共通レイアウトが {@code ${@navigationRegistry.items()}} で参照する。
 *
 * <p>core は機能モジュールに依存できないので、機能モジュールの画面へのリンクはここに Bean として集める。
 */
public final class NavigationRegistry {

    private final List<NavigationItem> items;

    public NavigationRegistry(List<NavigationItem> items) {
        // 並び順が同じ項目は、渡された順を保つ（安定な並べ替え）
        this.items = items.stream()
                .sorted(Comparator.comparingInt(NavigationItem::order))
                .toList();
    }

    /** 並び順の昇順の、変更できない一覧。 */
    public List<NavigationItem> items() {
        return items;
    }
}
