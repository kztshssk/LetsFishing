package com.letsfishing.core.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

class NavigationRegistryTest {

    @Test
    void 登録された項目を並び順の昇順で返す() {
        NavigationItem forecast = new NavigationItem("予報", "/forecast", 20);
        NavigationItem spots = new NavigationItem("釣り場", "/spots", 10);
        NavigationItem compare = new NavigationItem("比較", "/compare", 30);

        NavigationRegistry registry = new NavigationRegistry(List.of(compare, forecast, spots));

        assertThat(registry.items()).containsExactly(spots, forecast, compare);
    }

    @Test
    void 項目がなくても作れる() {
        assertThat(new NavigationRegistry(List.of()).items()).isEmpty();
    }

    @Test
    void 返す一覧は変更できず渡した一覧の変更の影響も受けない() {
        List<NavigationItem> source = new ArrayList<>(List.of(new NavigationItem("釣り場", "/spots", 10)));
        NavigationRegistry registry = new NavigationRegistry(source);

        source.add(new NavigationItem("予報", "/forecast", 20));

        assertThat(registry.items()).hasSize(1);
        assertThatThrownBy(() -> registry.items().add(new NavigationItem("比較", "/compare", 30)))
                .isInstanceOf(UnsupportedOperationException.class);
    }

    @Test
    void 表示名が空の項目は作れない() {
        assertThatIllegalArgumentException().isThrownBy(() -> new NavigationItem(" ", "/spots", 10));
    }

    @Test
    void スラッシュで始まらないパスの項目は作れない() {
        assertThatIllegalArgumentException().isThrownBy(() -> new NavigationItem("釣り場", "spots", 10));
    }
}
