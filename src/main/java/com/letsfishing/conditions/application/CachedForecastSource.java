package com.letsfishing.conditions.application;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.SourceState;
import com.letsfishing.conditions.SourceStatus;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.ForecastWindow;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.SourcedSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Objects;
import java.util.Optional;
import java.util.function.Function;
import org.jspecify.annotations.Nullable;

/**
 * 予報の取得の方針（保存期間、控える期間、許容期間）を、気象と海洋で共通に扱う（要件 7.1、7.2、7.3、7.6、8.1、8.2）。
 *
 * <p>順に次のとおり判定する（design「予報の取得の方針（CachedForecastSource）」の図）。
 *
 * <ol>
 *   <li>保存期間内の保存結果があれば、取得せずにそれを使う（{@code OK}）。「保存結果がある」は、保存した 4 日分が要求の期間をすべて含む場合に限る
 *   <li>失敗の直後で控える期間内なら取得せず、古い保存結果か値なしにする（理由 {@link SourceProblem#BACKING_OFF}）
 *   <li>外部から取得する。成功したら保存して使う（{@code OK}）。失敗したら失敗時刻と、次に問い合わせてよい時刻を記録する
 *   <li>許容期間内の保存結果が要求の期間の 1 日以上を含めば、それを古い結果として使う（{@code OK}、{@code stale = true}）。含まれない日の時刻は値なしになる
 *   <li>どれもなければ値なし（{@code MISSING}）
 * </ol>
 *
 * <p>要求の中ではリトライしない。キャッシュの読み書きの失敗は出力 port が「なし」「何もしない」に変えるので、ここでは扱わない（error-handling.md）。トランザクションを持たず、外部の呼び出しはキャッシュの読み書きの外で行う。
 *
 * @param <T> {@link WeatherSeries} か {@link MarineSeries}
 */
public final class CachedForecastSource<T> {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    private final ForecastKind kind;
    private final Function<ForecastWindow, FetchResult<T>> fetcher;
    private final Function<ForecastKey, Optional<CachedForecast<T>>> finder;
    private final Saver<T> saver;
    private final ForecastCache cache;
    private final ConditionsSettings settings;
    private final Clock clock;

    @FunctionalInterface
    private interface Saver<T> {
        void save(ForecastKey key, T series, LocalDate windowStart, ZonedDateTime fetchedAt);
    }

    private CachedForecastSource(
            ForecastKind kind,
            Function<ForecastWindow, FetchResult<T>> fetcher,
            Function<ForecastKey, Optional<CachedForecast<T>>> finder,
            Saver<T> saver,
            ForecastCache cache,
            ConditionsSettings settings,
            Clock clock) {
        this.kind = kind;
        this.fetcher = fetcher;
        this.finder = finder;
        this.saver = saver;
        this.cache = cache;
        this.settings = Objects.requireNonNull(settings, "settings must not be null");
        this.clock = Objects.requireNonNull(clock, "clock must not be null");
    }

    /**
     * 気象予報の取得の方針。
     *
     * @param fetcher 気象予報の取得
     * @param cache 予報の保存
     * @param settings 保存期間・許容期間・控える期間
     * @param clock 現在時刻
     */
    public static CachedForecastSource<WeatherSeries> weather(
            WeatherForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock) {
        Objects.requireNonNull(fetcher, "fetcher must not be null");
        Objects.requireNonNull(cache, "cache must not be null");
        return new CachedForecastSource<>(
                ForecastKind.WEATHER,
                window -> fetcher.fetch(window.location(), window.startDate(), window.endDate()),
                cache::findWeather,
                cache::saveWeather,
                cache,
                settings,
                clock);
    }

    /**
     * 海洋予報の取得の方針。
     *
     * @param fetcher 海洋予報の取得
     * @param cache 予報の保存
     * @param settings 保存期間・許容期間・控える期間
     * @param clock 現在時刻
     */
    public static CachedForecastSource<MarineSeries> marine(
            MarineForecastFetcher fetcher, ForecastCache cache, ConditionsSettings settings, Clock clock) {
        Objects.requireNonNull(fetcher, "fetcher must not be null");
        Objects.requireNonNull(cache, "cache must not be null");
        return new CachedForecastSource<>(
                ForecastKind.MARINE,
                window -> fetcher.fetch(window.location(), window.startDate(), window.endDate()),
                cache::findMarine,
                cache::saveMarine,
                cache,
                settings,
                clock);
    }

    /**
     * 要求の期間をまかなえる系列と取得状態を返す。値がなければ {@code series} は null。
     *
     * <p>系列は保存した 4 日分のまま返す。要求の期間の時刻は、組み立てが系列から切り出す（古い結果に含まれない日の時刻は値なしになる）。
     *
     * @param window 取得するときの窓（今日〜3 日後）。保存のキーもこの座標から作る
     * @param from 要求の期間の開始日（含む）
     * @param to 要求の期間の終了日（含む）
     * @return 系列と取得状態
     * @throws IllegalArgumentException 開始日が終了日より後のとき
     */
    public SourcedSeries<T> get(ForecastWindow window, LocalDate from, LocalDate to) {
        Objects.requireNonNull(window, "window must not be null");
        Objects.requireNonNull(from, "from must not be null");
        Objects.requireNonNull(to, "to must not be null");
        if (from.isAfter(to)) {
            throw new IllegalArgumentException("from must not be after to: " + from + " > " + to);
        }
        ZonedDateTime now = ZonedDateTime.now(clock).withZoneSameInstant(TOKYO);
        ForecastKey key = window.key();
        Optional<CachedForecast<T>> cached = finder.apply(key);
        CachedForecast.@Nullable Saved<T> saved =
                cached.map(CachedForecast::saved).orElse(null);

        if (saved != null && isFresh(saved, now) && savedWindow(window, saved).covers(from, to)) {
            return new SourcedSeries<>(
                    saved.series(), new SourceStatus(SourceState.OK, saved.fetchedAt(), false, null));
        }
        if (cached.isPresent() && isBackingOff(cached.get(), now)) {
            return staleOrMissing(window, saved, from, to, now, SourceProblem.BACKING_OFF);
        }
        return switch (fetcher.apply(window)) {
            case FetchResult.Fetched<T> fetched -> {
                saver.save(key, fetched.value(), window.startDate(), fetched.fetchedAt());
                yield new SourcedSeries<>(
                        fetched.value(), new SourceStatus(SourceState.OK, fetched.fetchedAt(), false, null));
            }
            case FetchResult.Failed<T> failed -> {
                cache.recordFailure(kind, key, now, retryNotBefore(now, failed.retryAfter()));
                yield staleOrMissing(window, saved, from, to, now, failed.reason());
            }
        };
    }

    private boolean isFresh(CachedForecast.Saved<T> saved, ZonedDateTime now) {
        return now.isBefore(saved.fetchedAt().plus(settings.forecastTtl()));
    }

    private boolean isBackingOff(CachedForecast<T> cached, ZonedDateTime now) {
        ZonedDateTime retryNotBefore = cached.retryNotBefore();
        if (retryNotBefore != null && now.isBefore(retryNotBefore)) {
            return true;
        }
        ZonedDateTime lastFailedAt = cached.lastFailedAt();
        return lastFailedAt != null && now.isBefore(lastFailedAt.plus(settings.failureBackoff()));
    }

    /** 控える期間の終わり。{@code Retry-After} が控える期間より長ければそちらを使う。 */
    private ZonedDateTime retryNotBefore(ZonedDateTime now, @Nullable Duration retryAfter) {
        Duration backoff = settings.failureBackoff();
        if (retryAfter != null && retryAfter.compareTo(backoff) > 0) {
            backoff = retryAfter;
        }
        return now.plus(backoff);
    }

    /** 許容期間内で要求の期間の 1 日以上を含む保存結果があれば古い結果、なければ値なし。 */
    private SourcedSeries<T> staleOrMissing(
            ForecastWindow window,
            CachedForecast.@Nullable Saved<T> saved,
            LocalDate from,
            LocalDate to,
            ZonedDateTime now,
            SourceProblem problem) {
        if (saved != null
                && now.isBefore(saved.fetchedAt().plus(settings.staleAllowance()))
                && overlaps(savedWindow(window, saved), from, to)) {
            return new SourcedSeries<>(
                    saved.series(), new SourceStatus(SourceState.OK, saved.fetchedAt(), true, problem));
        }
        return new SourcedSeries<>(null, new SourceStatus(SourceState.MISSING, null, false, problem));
    }

    private static <T> ForecastWindow savedWindow(ForecastWindow window, CachedForecast.Saved<T> saved) {
        return ForecastWindow.startingOn(window.location(), saved.windowStart());
    }

    private static boolean overlaps(ForecastWindow saved, LocalDate from, LocalDate to) {
        return !to.isBefore(saved.startDate()) && !from.isAfter(saved.endDate());
    }
}
