package com.letsfishing.spots.domain;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotType;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class SpotOrderTest {

    private static Spot spot(UUID id, String name) {
        return Spot.register(
                new SpotId(id),
                new SpotDraft(name, new Coordinates(35, 139), SpotType.BREAKWATER, 0, null, true, null));
    }

    private static List<String> namesOf(List<Spot> spots) {
        return spots.stream().map(spot -> spot.name().value()).toList();
    }

    @Test
    void 日本語の名前を五十音の順に並べる() {
        List<Spot> spots = new ArrayList<>(List.of(
                spot(UUID.randomUUID(), "さば港"),
                spot(UUID.randomUUID(), "あじ浜"),
                spot(UUID.randomUUID(), "かさご磯"),
                spot(UUID.randomUUID(), "いわし堤防")));

        for (int i = 0; i < 5; i++) {
            Collections.shuffle(spots);
            spots.sort(SpotOrder.BY_NAME);

            assertThat(namesOf(spots)).containsExactly("あじ浜", "いわし堤防", "かさご磯", "さば港");
        }
    }

    @Test
    void ひらがなとカタカナが混ざっても文字コードの順ではなく五十音の順に並べる() {
        // 文字コードの順なら「カ」(U+30AB) は「さ」(U+3055) より後ろになる
        List<Spot> spots = new ArrayList<>(List.of(
                spot(UUID.randomUUID(), "さば港"), spot(UUID.randomUUID(), "カサゴ磯"), spot(UUID.randomUUID(), "あじ浜")));

        spots.sort(SpotOrder.BY_NAME);

        assertThat(namesOf(spots)).containsExactly("あじ浜", "カサゴ磯", "さば港");
    }

    @Test
    void 同じ名前なら識別子の順に並べる() {
        Spot first = spot(UUID.fromString("00000000-0000-0000-0000-000000000001"), "城ヶ島");
        Spot second = spot(UUID.fromString("00000000-0000-0000-0000-000000000002"), "城ヶ島");

        List<Spot> spots = new ArrayList<>(List.of(second, first));
        spots.sort(SpotOrder.BY_NAME);

        assertThat(spots).containsExactly(first, second);
        assertThat(SpotOrder.BY_NAME.compare(first, second)).isNegative();
        assertThat(SpotOrder.BY_NAME.compare(second, first)).isPositive();
        assertThat(SpotOrder.BY_NAME.compare(first, first)).isZero();
    }
}
