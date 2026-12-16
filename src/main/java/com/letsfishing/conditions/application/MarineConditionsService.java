package com.letsfishing.conditions.application;

import com.letsfishing.conditions.Attribution;
import com.letsfishing.conditions.ConditionsQuery;
import com.letsfishing.conditions.MarineConditions;
import com.letsfishing.conditions.MarineConditionsUseCase;
import com.letsfishing.conditions.domain.ConditionsAssembler;
import com.letsfishing.conditions.domain.ConditionsQueryRule;
import com.letsfishing.conditions.domain.ForecastWindow;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.SourceAttributions;
import com.letsfishing.conditions.domain.SourcedSeries;
import com.letsfishing.conditions.domain.TideTableResult;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.AppTime;
import java.time.Clock;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.function.Supplier;
import org.jspecify.annotations.Nullable;
import org.slf4j.MDC;

/**
 * {@link MarineConditionsUseCase} の実装。要求を検証し、気象・海洋予報・潮位表の取得を並行に行って結果を組み立てる（要件 1.1、1.7、6.5、8.2、8.4、9.4）。
 *
 * <ul>
 *   <li>今日（Asia/Tokyo）は {@link Clock} から要求ごとに 1 回だけ求め、検証と取得の窓に同じ日を使う
 *   <li>3 つの取得は、要求ごとに作る仮想スレッドの {@link ExecutorService} で並行に行い、すべて終わるのを待ってから組み立てる。待ち時間の上限は 1
 *       ソース分（時間切れはクライアントの設定値）
 *   <li>外部ソースの失敗は取得の方針が取得状態に変えるので、1 つのソースの失敗でも他のソースの値と状態を返す
 *   <li>取得の方針が投げた想定外の例外（バグ）は、欠損にせずそのまま上げる（ERROR は共通のハンドラで 1 回出す、error-handling.md）
 *   <li>日の出・日の入り、月齢、潮回りは組み立ての中で外部ソースによらず求める
 *   <li>トランザクションを持たない。キャッシュの読み書きはアダプタの中で短く完結し、外部の呼び出しはその外で行う
 *   <li>引数の座標・期間・地点コードだけを使い、釣り場の登録情報は参照しない
 * </ul>
 *
 * <p>Spring の注釈を付けず、{@code config} で Bean として生成する。
 */
public class MarineConditionsService implements MarineConditionsUseCase {

    private final CachedForecastSource<WeatherSeries> weather;
    private final CachedForecastSource<MarineSeries> marine;
    private final TideTableSource tide;
    private final ConditionsAssembler assembler;
    private final Clock clock;

    /**
     * @param weather 気象予報の取得の方針
     * @param marine 海洋予報の取得の方針
     * @param tide 潮位表の取得の方針
     * @param settings 波の格子点の警告距離
     * @param clock 今日を求める時計（取得の方針と同じものを渡す）
     */
    public MarineConditionsService(
            CachedForecastSource<WeatherSeries> weather,
            CachedForecastSource<MarineSeries> marine,
            TideTableSource tide,
            ConditionsSettings settings,
            Clock clock) {
        this.weather = Objects.requireNonNull(weather, "weather must not be null");
        this.marine = Objects.requireNonNull(marine, "marine must not be null");
        this.tide = Objects.requireNonNull(tide, "tide must not be null");
        Objects.requireNonNull(settings, "settings must not be null");
        this.assembler = new ConditionsAssembler(settings.waveGridWarningDistanceKm());
        this.clock = Objects.requireNonNull(clock, "clock must not be null");
    }

    @Override
    public MarineConditions get(ConditionsQuery query) {
        Objects.requireNonNull(query, "query must not be null");
        LocalDate today = LocalDate.now(clock.withZone(AppTime.ZONE));
        ConditionsQueryRule.validate(query, today);

        ForecastWindow window = ForecastWindow.startingOn(query.location(), today);
        LocalDate from = query.startDate();
        LocalDate to = query.endDate();
        Future<SourcedSeries<WeatherSeries>> weatherResult;
        Future<SourcedSeries<MarineSeries>> marineResult;
        Future<TideTableResult> tideResult;
        try (ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor()) {
            weatherResult = executor.submit(withLogContext(() -> weather.get(window, from, to)));
            marineResult = executor.submit(withLogContext(() -> marine.get(window, from, to)));
            tideResult = executor.submit(
                    withLogContext(() -> tide.get(query.location(), query.tideStationCode(), from, to)));
        }
        // close() がすべての取得の終わりを待つので、ここでは結果がそろっている
        return assembler.assemble(query, resultOf(weatherResult), resultOf(marineResult), resultOf(tideResult));
    }

    @Override
    public List<Attribution> attributions() {
        return SourceAttributions.ALL;
    }

    /** 呼び出し元のログの文脈（要求 ID など）を、取得の仮想スレッドに引き継ぐ。 */
    private static <T> Callable<T> withLogContext(Supplier<T> task) {
        @Nullable Map<String, String> context = MDC.getCopyOfContextMap();
        return () -> {
            if (context == null) {
                MDC.clear();
            } else {
                MDC.setContextMap(context);
            }
            try {
                return task.get();
            } finally {
                MDC.clear();
            }
        };
    }

    /**
     * 終わった取得の結果。想定外の例外で終わったなら、{@link RuntimeException} と {@link Error} はそのまま、それ以外は {@link
     * IllegalStateException} に包んで投げる。
     */
    private static <T> T resultOf(Future<T> future) {
        return switch (future.state()) {
            case SUCCESS -> future.resultNow();
            case FAILED -> {
                Throwable failure = future.exceptionNow();
                if (failure instanceof RuntimeException runtime) {
                    throw runtime;
                }
                if (failure instanceof Error error) {
                    throw error;
                }
                throw new IllegalStateException("fetch failed", failure);
            }
            case CANCELLED, RUNNING -> throw new IllegalStateException("fetch did not complete: " + future.state());
        };
    }
}
