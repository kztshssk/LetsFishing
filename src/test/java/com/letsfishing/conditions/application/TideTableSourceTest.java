package com.letsfishing.conditions.application;

import static org.assertj.core.api.Assertions.assertThat;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.conditions.domain.GeoDistance;
import com.letsfishing.conditions.domain.TideStation;
import com.letsfishing.conditions.domain.TideTableResult;
import com.letsfishing.conditions.domain.TideTableYear;
import com.letsfishing.core.Coordinates;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/**
 * 潮位表の取得の方針（design「TideTableSource」「潮汐の決め方」、要件 4.1、4.2、4.3、4.4、7.4、7.5）。
 *
 * <p>フェイクの取得は、結果を決めていない地点・年で呼ばれると例外を投げる。「取得しない」場面では結果を決めないことで、取得しなかったことを確かめる。
 */
class TideTableSourceTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime NOW = TODAY.atTime(9, 0).atZone(TOKYO);

    /** 控える期間 5 分、掲載なしの記録 24 時間、上限距離 50 km（既定値）。 */
    private static final ConditionsSettings SETTINGS = new ConditionsSettings(
            Duration.ofHours(2), Duration.ofHours(12), Duration.ofMinutes(5), Duration.ofHours(24), 5, 50);

    private static final TideStation MERA = TideStation.ofDegreesMinutes("MR", "布良", 34, 55, 139, 50);
    private static final TideStation TOKYO_STATION = TideStation.ofDegreesMinutes("TK", "東京", 35, 39, 139, 46);

    /** 布良の近く。 */
    private static final Coordinates NEAR_MERA = new Coordinates(34.92, 139.83);
    /** 東京の近く。 */
    private static final Coordinates NEAR_TOKYO = new Coordinates(35.6, 139.8);
    /** どの地点からも 50 km より遠い（八丈島の南の沖）。 */
    private static final Coordinates OFFSHORE = new Coordinates(32.0, 140.0);

    private final FakeTideTableFetcher fetcher = new FakeTideTableFetcher();
    private final InMemoryTideTableCache cache = new InMemoryTideTableCache();
    private final InMemoryTideStationRepository stations =
            new InMemoryTideStationRepository().with(MERA, TOKYO_STATION);

    private TideTableSource sourceAt(ZonedDateTime now) {
        return new TideTableSource(fetcher, cache, stations, SETTINGS, Clock.fixed(now.toInstant(), TOKYO));
    }

    /** 布良（指定）の今日〜2 日後を要求する。 */
    private TideTableResult getMera(ZonedDateTime now) {
        return sourceAt(now).get(NEAR_MERA, "MR", TODAY, TODAY.plusDays(2));
    }

    /** 指定の日を毎時潮位 100 cm、満干なしで載せた潮位表のテキスト（1 日 136 文字の行）。 */
    private static String table(String stationCode, LocalDate... dates) {
        return Arrays.stream(dates)
                .map(date -> "100".repeat(24)
                        + String.format("%2d%2d%2d", date.getYear() % 100, date.getMonthValue(), date.getDayOfMonth())
                        + stationCode
                        + "9999999".repeat(8))
                .collect(Collectors.joining("\n", "", "\n"));
    }

    /** 2026-12-13〜2026-12-31 を載せた布良の潮位表。 */
    private static String mera2026() {
        return table(
                "MR",
                LocalDate.of(2026, 12, 13).datesUntil(LocalDate.of(2027, 1, 1)).toArray(LocalDate[]::new));
    }

    /** 2027-01-01〜2027-01-05 を載せた布良の潮位表。 */
    private static String mera2027() {
        return table(
                "MR",
                LocalDate.of(2027, 1, 1).datesUntil(LocalDate.of(2027, 1, 6)).toArray(LocalDate[]::new));
    }

    private static TideTableFetcher.TideTableFetch found(String text, ZonedDateTime fetchedAt) {
        return new TideTableFetcher.TideTableFetch.Found(text, fetchedAt);
    }

    @Nested
    class 観測地点の決め方 {

        @Test
        void 指定の地点がマスタにあれば名称と座標と距離を付けて指定として示す() {
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            TideTableResult result = getMera(NOW);

            assertThat(result.selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.station())
                    .isEqualTo(new TideStationRef(
                            "MR", "布良", MERA.location(), GeoDistance.distanceKm(NEAR_MERA, MERA.location())));
            assertThat(result.unavailableReason()).isNull();
            assertThat(result.years()).extracting(TideTableYear::year).containsExactly(2026);
        }

        @Test
        void 指定の地点が最寄りでなくても指定の地点を使う() {
            fetcher.willReturn("TK", 2026, found(table("TK", TODAY), NOW));

            TideTableResult result = sourceAt(NOW).get(NEAR_MERA, "TK", TODAY, TODAY);

            assertThat(result.selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.station())
                    .isNotNull()
                    .extracting(TideStationRef::code)
                    .isEqualTo("TK");
            assertThat(fetcher.calls()).containsExactly(new FakeTideTableFetcher.Call("TK", 2026));
        }

        @Test
        void 指定の地点がマスタになくても名称と座標なしでその地点を使う() {
            fetcher.willReturn("ZZ", 2026, found(table("ZZ", TODAY), NOW));

            TideTableResult result = sourceAt(NOW).get(NEAR_MERA, "ZZ", TODAY, TODAY);

            assertThat(result.selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.station()).isEqualTo(new TideStationRef("ZZ", null, null, null));
            assertThat(result.years()).extracting(TideTableYear::stationCode).containsExactly("ZZ");
            assertThat(result.unavailableReason()).isNull();
        }

        @Test
        void マスタの読み出しに失敗しても指定の地点は名称と座標なしで使う() {
            stations.failing();
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            TideTableResult result = getMera(NOW);

            assertThat(result.selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.station()).isEqualTo(new TideStationRef("MR", null, null, null));
            assertThat(result.years()).hasSize(1);
        }

        @Test
        void 指定がなければ上限距離の内の最寄りの地点を自動選択として示す() {
            fetcher.willReturn("TK", 2026, found(table("TK", TODAY), NOW));

            TideTableResult result = sourceAt(NOW).get(NEAR_TOKYO, null, TODAY, TODAY);

            assertThat(result.selection()).isEqualTo(StationSelection.NEAREST);
            assertThat(result.station())
                    .isEqualTo(new TideStationRef(
                            "TK",
                            "東京",
                            TOKYO_STATION.location(),
                            GeoDistance.distanceKm(NEAR_TOKYO, TOKYO_STATION.location())));
            assertThat(result.years()).extracting(TideTableYear::stationCode).containsExactly("TK");
        }

        @Test
        void 上限距離の内に地点がなければ地点なしで潮位表を問い合わせない() {
            TideTableResult result = sourceAt(NOW).get(OFFSHORE, null, TODAY, TODAY);

            assertThat(result)
                    .isEqualTo(new TideTableResult(
                            null, StationSelection.NONE, List.of(), SourceProblem.NO_STATION_NEARBY, null));
            assertThat(fetcher.calls()).isEmpty();
        }

        @Test
        void マスタの読み出しに失敗したら地点なしで理由は障害にし潮位表を問い合わせない() {
            stations.failing();

            TideTableResult result = sourceAt(NOW).get(NEAR_MERA, null, TODAY, TODAY);

            assertThat(result)
                    .isEqualTo(new TideTableResult(
                            null, StationSelection.NONE, List.of(), SourceProblem.UPSTREAM_ERROR, null));
            assertThat(fetcher.calls()).isEmpty();
        }
    }

    @Nested
    class 年ごとに1回だけ取得する {

        @Test
        void 取得した潮位表を保存し次の要求では問い合わせない() {
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            TideTableResult first = getMera(NOW);
            TideTableResult second = getMera(NOW.plusDays(1));

            assertThat(fetcher.calls()).containsExactly(new FakeTideTableFetcher.Call("MR", 2026));
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Found(mera2026(), NOW));
            assertThat(second).isEqualTo(first);
            assertThat(second.fetchedAt()).isEqualTo(NOW);
            assertThat(second.years().getFirst().day(TODAY)).isPresent();
        }

        @Test
        void 保存した潮位表があれば一度も問い合わせない() {
            ZonedDateTime longAgo = NOW.minusDays(200);
            cache.saveFound("MR", 2026, mera2026(), longAgo);

            TideTableResult result = getMera(NOW);

            assertThat(fetcher.calls()).isEmpty();
            assertThat(result.years()).extracting(TideTableYear::year).containsExactly(2026);
            assertThat(result.fetchedAt()).isEqualTo(longAgo);
            assertThat(result.unavailableReason()).isNull();
        }

        @Test
        void 地点が違えば別に取得する() {
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW))
                    .willReturn("TK", 2026, found(table("TK", TODAY), NOW));

            getMera(NOW);
            sourceAt(NOW).get(NEAR_TOKYO, null, TODAY, TODAY);
            getMera(NOW);
            sourceAt(NOW).get(NEAR_TOKYO, null, TODAY, TODAY);

            assertThat(fetcher.calls())
                    .containsExactly(
                            new FakeTideTableFetcher.Call("MR", 2026), new FakeTideTableFetcher.Call("TK", 2026));
        }

        @Test
        void 保存に失敗しても取得した潮位表を使う() {
            cache.failing();
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            TideTableResult result = getMera(NOW);

            assertThat(result.years()).hasSize(1);
            assertThat(result.fetchedAt()).isEqualTo(NOW);
            assertThat(result.unavailableReason()).isNull();
        }
    }

    @Nested
    class 年をまたぐ期間 {

        private static final LocalDate DEC_31 = LocalDate.of(2026, 12, 31);

        @Test
        void 期間の年の2年分の潮位表を取得して使う() {
            ZonedDateTime fetched2027 = NOW.plusMinutes(1);
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW))
                    .willReturn("MR", 2027, found(mera2027(), fetched2027));

            TideTableResult result = sourceAt(NOW).get(NEAR_MERA, "MR", DEC_31, DEC_31.plusDays(2));

            assertThat(fetcher.calls())
                    .containsExactly(
                            new FakeTideTableFetcher.Call("MR", 2026), new FakeTideTableFetcher.Call("MR", 2027));
            assertThat(result.years()).extracting(TideTableYear::year).containsExactly(2026, 2027);
            assertThat(result.unavailableReason()).isNull();
            // 古いほうの取得時刻を示す
            assertThat(result.fetchedAt()).isEqualTo(NOW);
        }

        @Test
        void 片方の年が掲載なしなら得られた年だけを返し理由を示す() {
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW))
                    .willReturn("MR", 2027, new TideTableFetcher.TideTableFetch.NotPublished());

            TideTableResult result = sourceAt(NOW).get(NEAR_MERA, "MR", DEC_31, DEC_31.plusDays(1));

            assertThat(result.years()).extracting(TideTableYear::year).containsExactly(2026);
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.NOT_PUBLISHED);
        }

        @Test
        void 期間が1年の中なら1年分だけ取得する() {
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            getMera(NOW);

            assertThat(fetcher.calls()).containsExactly(new FakeTideTableFetcher.Call("MR", 2026));
        }
    }

    @Nested
    class 掲載なしの記録 {

        @Test
        void 掲載なしを記録して理由を示す() {
            fetcher.willReturn("MR", 2026, new TideTableFetcher.TideTableFetch.NotPublished());

            TideTableResult result = getMera(NOW);

            assertThat(result.station()).isNotNull();
            assertThat(result.selection()).isEqualTo(StationSelection.SPECIFIED);
            assertThat(result.years()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.NOT_PUBLISHED);
            assertThat(result.fetchedAt()).isNull();
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.NotPublished(NOW));
        }

        @Test
        void 記録から24時間の間は問い合わせない() {
            cache.saveNotPublished("MR", 2026, NOW);

            TideTableResult result = getMera(NOW.plusHours(24).minusSeconds(1));

            assertThat(fetcher.calls()).isEmpty();
            assertThat(result.years()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.NOT_PUBLISHED);
        }

        @Test
        void 記録から24時間ちょうどで問い合わせ直す() {
            cache.saveNotPublished("MR", 2026, NOW);
            ZonedDateTime later = NOW.plusHours(24);
            fetcher.willReturn("MR", 2026, found(mera2026(), later));

            TideTableResult result = getMera(later);

            assertThat(fetcher.calls()).containsExactly(new FakeTideTableFetcher.Call("MR", 2026));
            assertThat(result.years()).hasSize(1);
            assertThat(result.unavailableReason()).isNull();
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Found(mera2026(), later));
        }
    }

    @Nested
    class 取得の失敗 {

        @Test
        void 失敗を記録して理由を示す() {
            fetcher.willReturn("MR", 2026, new TideTableFetcher.TideTableFetch.Failed(SourceProblem.TIMEOUT));

            TideTableResult result = getMera(NOW);

            assertThat(result.years()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.TIMEOUT);
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Failed(NOW));
        }

        @Test
        void 控える期間の内は問い合わせない() {
            cache.recordFailure("MR", 2026, NOW);

            TideTableResult result = getMera(NOW.plusMinutes(5).minusSeconds(1));

            assertThat(fetcher.calls()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.BACKING_OFF);
        }

        @Test
        void 控える期間を過ぎたら問い合わせ直す() {
            cache.recordFailure("MR", 2026, NOW);
            ZonedDateTime later = NOW.plusMinutes(5);
            fetcher.willReturn("MR", 2026, found(mera2026(), later));

            TideTableResult result = getMera(later);

            assertThat(fetcher.calls()).hasSize(1);
            assertThat(result.unavailableReason()).isNull();
        }

        @Test
        void 形式の誤りの本文は保存せず失敗として記録する() {
            fetcher.willReturn("MR", 2026, found("not a tide table\n", NOW));

            TideTableResult result = getMera(NOW);

            assertThat(result.years()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.MALFORMED_RESPONSE);
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Failed(NOW));
        }

        @Test
        void 別の年の潮位表は形式の誤りにする() {
            fetcher.willReturn("MR", 2026, found(mera2027(), NOW));

            TideTableResult result = getMera(NOW);

            assertThat(result.years()).isEmpty();
            assertThat(result.unavailableReason()).isEqualTo(SourceProblem.MALFORMED_RESPONSE);
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Failed(NOW));
        }

        @Test
        void 保存した本文が読めなければ保存結果なしとして取り直す() {
            cache.saveFound("MR", 2026, "broken\n", NOW.minusDays(1));
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            TideTableResult result = getMera(NOW);

            assertThat(fetcher.calls()).hasSize(1);
            assertThat(result.years()).hasSize(1);
            assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Found(mera2026(), NOW));
        }

        @Test
        void キャッシュを読めなくても外部から取得して使う() {
            cache.failing();
            fetcher.willReturn("MR", 2026, found(mera2026(), NOW));

            getMera(NOW);
            TideTableResult result = getMera(NOW);

            assertThat(fetcher.calls()).hasSize(2);
            assertThat(result.years()).hasSize(1);
        }
    }
}
