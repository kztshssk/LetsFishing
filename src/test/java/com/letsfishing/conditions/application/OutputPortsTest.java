package com.letsfishing.conditions.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.SourcedSeries;
import com.letsfishing.conditions.domain.TideStation;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * 出力 port と受け渡しの型（要件 8.2、10.4）。
 *
 * <p>取得の結果は sealed interface で、許可された実装が「取得できた／できなかった」の 2 つだけであることを確かめる。{@code default} のない switch
 * で両方を扱う {@link #describe} がコンパイルできること自体が、網羅性の検査になっている。フェイクが出力 port として使え、外部に出ずに差し替えられることも確かめる。
 */
class OutputPortsTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Coordinates MERA = new Coordinates(34.92, 139.83);
    private static final LocalDate TODAY = LocalDate.of(2026, 12, 15);
    private static final ZonedDateTime NOW = TODAY.atTime(9, 0).atZone(TOKYO);
    private static final ForecastKey KEY = ForecastKey.of(MERA);

    private static final WeatherSeries WEATHER = new WeatherSeries(List.of());
    private static final MarineSeries MARINE = new MarineSeries(MERA, List.of());

    /** default を書かない switch。取得の結果の片方を扱わなければコンパイルできない。 */
    private static <T> String describe(FetchResult<T> result) {
        return switch (result) {
            case FetchResult.Fetched<T> fetched -> "fetched at " + fetched.fetchedAt();
            case FetchResult.Failed<T> failed -> "failed: " + failed.reason();
        };
    }

    private static String describe(TideTableFetcher.TideTableFetch fetch) {
        return switch (fetch) {
            case TideTableFetcher.TideTableFetch.Found found ->
                "found " + found.text().length();
            case TideTableFetcher.TideTableFetch.NotPublished notPublished -> "not published";
            case TideTableFetcher.TideTableFetch.Failed failed -> "failed: " + failed.reason();
        };
    }

    private static String describe(CachedTideTable cached) {
        return switch (cached) {
            case CachedTideTable.Found found -> "found at " + found.fetchedAt();
            case CachedTideTable.NotPublished notPublished -> "not published at " + notPublished.checkedAt();
            case CachedTideTable.Failed failed -> "failed at " + failed.failedAt();
        };
    }

    private static List<Class<?>> permitted(Class<?> sealed) {
        assertThat(sealed.isSealed()).as(sealed.getSimpleName() + " is sealed").isTrue();
        return Arrays.asList(sealed.getPermittedSubclasses());
    }

    // ---- 取得の結果

    @Test
    void 取得の結果は取得できたとできなかったの2つだけ() {
        assertThat(permitted(FetchResult.class))
                .containsExactlyInAnyOrder(FetchResult.Fetched.class, FetchResult.Failed.class);
        assertThat(FetchResult.Fetched.class.isRecord()).isTrue();
        assertThat(FetchResult.Failed.class.isRecord()).isTrue();

        assertThat(describe(new FetchResult.Fetched<>(WEATHER, NOW))).isEqualTo("fetched at " + NOW);
        assertThat(describe(new FetchResult.Failed<WeatherSeries>(SourceProblem.RATE_LIMITED, Duration.ofSeconds(30))))
                .isEqualTo("failed: RATE_LIMITED");
    }

    @Test
    void 取得できなかった結果は理由を必須にし控える期間は省略できる() {
        SourceProblem noReason = null;
        FetchResult.Failed<MarineSeries> withoutRetryAfter = new FetchResult.Failed<>(SourceProblem.TIMEOUT, null);

        assertThat(withoutRetryAfter.retryAfter()).isNull();
        assertThatThrownBy(() -> new FetchResult.Failed<MarineSeries>(noReason, null))
                .isInstanceOf(NullPointerException.class);
        assertThatThrownBy(
                        () -> new FetchResult.Failed<MarineSeries>(SourceProblem.RATE_LIMITED, Duration.ofSeconds(-1)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 取得できた結果は値と取得時刻を必須にする() {
        WeatherSeries noValue = null;
        ZonedDateTime noTime = null;

        assertThatThrownBy(() -> new FetchResult.Fetched<>(noValue, NOW)).isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new FetchResult.Fetched<>(WEATHER, noTime)).isInstanceOf(NullPointerException.class);
    }

    @Test
    void 潮位表の取得の結果は本文と掲載なしと失敗の3つだけ() {
        assertThat(permitted(TideTableFetcher.TideTableFetch.class))
                .containsExactlyInAnyOrder(
                        TideTableFetcher.TideTableFetch.Found.class,
                        TideTableFetcher.TideTableFetch.NotPublished.class,
                        TideTableFetcher.TideTableFetch.Failed.class);

        assertThat(describe(new TideTableFetcher.TideTableFetch.Found("abc", NOW)))
                .isEqualTo("found 3");
        assertThat(describe(new TideTableFetcher.TideTableFetch.NotPublished())).isEqualTo("not published");
        assertThat(describe(new TideTableFetcher.TideTableFetch.Failed(SourceProblem.UPSTREAM_ERROR)))
                .isEqualTo("failed: UPSTREAM_ERROR");
    }

    @Test
    void 保存した潮位表は本文と掲載なしと失敗の3つだけ() {
        assertThat(permitted(CachedTideTable.class))
                .containsExactlyInAnyOrder(
                        CachedTideTable.Found.class, CachedTideTable.NotPublished.class, CachedTideTable.Failed.class);

        assertThat(describe(new CachedTideTable.Found("abc", NOW))).isEqualTo("found at " + NOW);
        assertThat(describe(new CachedTideTable.NotPublished(NOW))).isEqualTo("not published at " + NOW);
        assertThat(describe(new CachedTideTable.Failed(NOW))).isEqualTo("failed at " + NOW);
    }

    // ---- フェイク: 外部の取得

    @Test
    void 予報の取得のフェイクは積んだ結果を順に返し呼び出しを記録する() {
        FakeWeatherForecastFetcher fake = new FakeWeatherForecastFetcher();
        fake.willReturn(
                new FetchResult.Fetched<>(WEATHER, NOW), new FetchResult.Failed<>(SourceProblem.UPSTREAM_ERROR, null));
        WeatherForecastFetcher port = fake;

        assertThat(port.fetch(MERA, TODAY, TODAY.plusDays(3))).isInstanceOf(FetchResult.Fetched.class);
        assertThat(port.fetch(MERA, TODAY, TODAY.plusDays(3))).isInstanceOf(FetchResult.Failed.class);
        assertThat(fake.calls())
                .containsExactly(
                        new FakeForecastFetcher.Call(MERA, TODAY, TODAY.plusDays(3)),
                        new FakeForecastFetcher.Call(MERA, TODAY, TODAY.plusDays(3)));
        assertThatThrownBy(() -> port.fetch(MERA, TODAY, TODAY)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void 海洋予報の取得のフェイクも出力portとして使える() {
        FakeMarineForecastFetcher fake = new FakeMarineForecastFetcher();
        fake.willReturn(new FetchResult.Fetched<>(MARINE, NOW));
        MarineForecastFetcher port = fake;

        FetchResult<MarineSeries> result = port.fetch(MERA, TODAY, TODAY.plusDays(3));
        assertThat(result).isEqualTo(new FetchResult.Fetched<>(MARINE, NOW));
        assertThat(fake.calls()).containsExactly(new FakeForecastFetcher.Call(MERA, TODAY, TODAY.plusDays(3)));
    }

    @Test
    void 潮位表の取得のフェイクは地点と年ごとの結果を返し呼び出しを記録する() {
        FakeTideTableFetcher fake = new FakeTideTableFetcher()
                .willReturn("MR", 2026, new TideTableFetcher.TideTableFetch.Found("text", NOW))
                .willReturn("MR", 2027, new TideTableFetcher.TideTableFetch.NotPublished());
        TideTableFetcher port = fake;

        assertThat(port.fetch("MR", 2026)).isEqualTo(new TideTableFetcher.TideTableFetch.Found("text", NOW));
        assertThat(port.fetch("MR", 2027)).isEqualTo(new TideTableFetcher.TideTableFetch.NotPublished());
        assertThat(fake.calls())
                .containsExactly(new FakeTideTableFetcher.Call("MR", 2026), new FakeTideTableFetcher.Call("MR", 2027));
        assertThatThrownBy(() -> port.fetch("TK", 2026)).isInstanceOf(IllegalStateException.class);
    }

    // ---- フェイク: 予報のキャッシュ

    @Test
    void 予報のキャッシュは種類ごとに保存結果を読み出せる() {
        ForecastCache cache = new InMemoryForecastCache();

        cache.saveWeather(KEY, WEATHER, TODAY, NOW);

        CachedForecast<WeatherSeries> weather = cache.findWeather(KEY).orElseThrow();
        assertThat(weather.saved()).isEqualTo(new CachedForecast.Saved<>(WEATHER, TODAY, NOW));
        assertThat(weather.lastFailedAt()).isNull();
        assertThat(weather.retryNotBefore()).isNull();
        assertThat(cache.findMarine(KEY)).isEmpty();
    }

    @Test
    void 予報のキャッシュは失敗の記録で保存結果を消さない() {
        ForecastCache cache = new InMemoryForecastCache();
        ZonedDateTime failedAt = NOW.plusHours(3);
        ZonedDateTime retryNotBefore = failedAt.plusMinutes(5);

        cache.saveMarine(KEY, MARINE, TODAY, NOW);
        cache.recordFailure(ForecastKind.MARINE, KEY, failedAt, retryNotBefore);

        CachedForecast<MarineSeries> marine = cache.findMarine(KEY).orElseThrow();
        assertThat(marine.saved()).isEqualTo(new CachedForecast.Saved<>(MARINE, TODAY, NOW));
        assertThat(marine.lastFailedAt()).isEqualTo(failedAt);
        assertThat(marine.retryNotBefore()).isEqualTo(retryNotBefore);
    }

    @Test
    void 予報のキャッシュは保存結果がなくても失敗だけを記録できる() {
        ForecastCache cache = new InMemoryForecastCache();

        cache.recordFailure(ForecastKind.WEATHER, KEY, NOW, null);

        CachedForecast<WeatherSeries> weather = cache.findWeather(KEY).orElseThrow();
        assertThat(weather.saved()).isNull();
        assertThat(weather.lastFailedAt()).isEqualTo(NOW);
        assertThat(weather.retryNotBefore()).isNull();
    }

    @Test
    void 予報のキャッシュはDBの失敗では例外にせず読み出しはなし書き込みは何もしない() {
        InMemoryForecastCache fake = new InMemoryForecastCache();
        fake.saveWeather(KEY, WEATHER, TODAY, NOW);
        ForecastCache cache = fake.failing();

        cache.saveMarine(KEY, MARINE, TODAY, NOW);
        cache.recordFailure(ForecastKind.WEATHER, KEY, NOW, null);

        assertThat(cache.findWeather(KEY)).isEmpty();
        assertThat(cache.findMarine(KEY)).isEmpty();
        assertThat(fake.writes()).isEqualTo(1);
    }

    @Test
    void 保存した予報の保存結果は系列と初日と取得時刻を必須にする() {
        WeatherSeries noSeries = null;
        LocalDate noStart = null;
        ZonedDateTime noTime = null;

        assertThatThrownBy(() -> new CachedForecast.Saved<>(noSeries, TODAY, NOW))
                .isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new CachedForecast.Saved<>(WEATHER, noStart, NOW))
                .isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new CachedForecast.Saved<>(WEATHER, TODAY, noTime))
                .isInstanceOf(NullPointerException.class);
    }

    // ---- フェイク: 潮位表のキャッシュと観測地点マスタ

    @Test
    void 潮位表のキャッシュは地点と年ごとに最後の記録を読み出せる() {
        TideTableCache cache = new InMemoryTideTableCache();
        ZonedDateTime later = NOW.plusDays(1);

        cache.recordFailure("MR", 2026, NOW);
        cache.saveFound("MR", 2026, "text", later);
        cache.saveNotPublished("MR", 2027, NOW);

        assertThat(cache.find("MR", 2026)).contains(new CachedTideTable.Found("text", later));
        assertThat(cache.find("MR", 2027)).contains(new CachedTideTable.NotPublished(NOW));
        assertThat(cache.find("TK", 2026)).isEmpty();
    }

    @Test
    void 潮位表のキャッシュはDBの失敗では例外にせず読み出しはなし書き込みは何もしない() {
        InMemoryTideTableCache fake = new InMemoryTideTableCache();
        fake.saveFound("MR", 2026, "text", NOW);
        TideTableCache cache = fake.failing();

        cache.saveNotPublished("MR", 2027, NOW);
        cache.recordFailure("MR", 2026, NOW);

        assertThat(cache.find("MR", 2026)).isEmpty();
        assertThat(cache.find("MR", 2027)).isEmpty();
        assertThat(fake.writes()).isEqualTo(1);
    }

    @Test
    void 観測地点マスタのフェイクは全件と地点記号で読み出せDBの失敗ではなしを返し空のマスタと区別できる() {
        TideStation mera = TideStation.ofDegreesMinutes("MR", "布良", 34, 55, 139, 50);
        TideStation tokyo = TideStation.ofDegreesMinutes("TK", "東京", 35, 39, 139, 46);
        InMemoryTideStationRepository fake = new InMemoryTideStationRepository().with(mera, tokyo);
        TideStationRepository repository = fake;

        assertThat(repository.findAll())
                .hasValueSatisfying(all -> assertThat(all).containsExactly(mera, tokyo));
        assertThat(new InMemoryTideStationRepository().findAll()).contains(List.of());
        assertThat(repository.findByCode("MR")).contains(mera);
        assertThat(repository.findByCode("XX")).isEmpty();

        fake.failing();
        assertThat(repository.findAll()).isEmpty();
        assertThat(repository.findByCode("MR")).isEmpty();
    }

    // ---- 系列と取得状態の組（domain の型を application でそのまま使う）

    /** 取得の結果の両方の場合から、組み立ての入力（domain の系列と取得状態の組）を作れる。 */
    private static <T> SourcedSeries<T> toSourced(FetchResult<T> result) {
        return switch (result) {
            case FetchResult.Fetched<T> fetched ->
                new SourcedSeries<>(
                        fetched.value(), new SourceStatus(SourceState.OK, fetched.fetchedAt(), false, null));
            case FetchResult.Failed<T> failed ->
                new SourcedSeries<>(null, new SourceStatus(SourceState.MISSING, null, false, failed.reason()));
        };
    }

    @Test
    void 取得の結果から系列と取得状態の組を作れる() {
        SourcedSeries<WeatherSeries> fetched = toSourced(new FetchResult.Fetched<>(WEATHER, NOW));
        SourcedSeries<WeatherSeries> failed =
                toSourced(new FetchResult.Failed<WeatherSeries>(SourceProblem.TIMEOUT, null));

        assertThat(fetched.series()).isEqualTo(WEATHER);
        assertThat(fetched.status().fetchedAt()).isEqualTo(NOW);
        assertThat(failed.series()).isNull();
        assertThat(failed.status().problem()).isEqualTo(SourceProblem.TIMEOUT);
    }
}
