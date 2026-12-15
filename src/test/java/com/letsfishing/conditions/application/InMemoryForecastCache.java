package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import org.jspecify.annotations.Nullable;

/**
 * テスト用の、メモリ上の {@link ForecastCache}。
 *
 * <ul>
 *   <li>種類と保存のキーごとに 1 件を持つ（{@code forecast_cache} の主キーと同じ）
 *   <li>保存は保存結果だけを上書きし、失敗の記録はそのまま残す。失敗の記録は失敗の記録だけを上書きし、保存結果はそのまま残す
 *   <li>{@link #failing()} で DB の失敗を真似る。port の約束どおり、読み出しは なし、書き込みは何もしない
 *   <li>書き込みの回数を {@link #writes()} で数える
 *   <li>気象と海洋を並行に取得するテストで共有するので、読み書きを同期する
 * </ul>
 */
final class InMemoryForecastCache implements ForecastCache {

    private record RowKey(ForecastKind kind, ForecastKey key) {}

    private final Map<RowKey, CachedForecast<?>> rows = new HashMap<>();
    private boolean failing;
    private int writes;

    /** 以降の読み書きを DB の失敗として扱う。 */
    synchronized InMemoryForecastCache failing() {
        this.failing = true;
        return this;
    }

    /** 失敗した書き込みを除く、書き込みの回数。 */
    synchronized int writes() {
        return writes;
    }

    @Override
    public synchronized Optional<CachedForecast<WeatherSeries>> findWeather(ForecastKey key) {
        return find(ForecastKind.WEATHER, key);
    }

    @Override
    public synchronized Optional<CachedForecast<MarineSeries>> findMarine(ForecastKey key) {
        return find(ForecastKind.MARINE, key);
    }

    @Override
    public synchronized void saveWeather(
            ForecastKey key, WeatherSeries series, LocalDate windowStart, ZonedDateTime fetchedAt) {
        save(ForecastKind.WEATHER, key, new CachedForecast.Saved<>(series, windowStart, fetchedAt));
    }

    @Override
    public synchronized void saveMarine(
            ForecastKey key, MarineSeries series, LocalDate windowStart, ZonedDateTime fetchedAt) {
        save(ForecastKind.MARINE, key, new CachedForecast.Saved<>(series, windowStart, fetchedAt));
    }

    @Override
    public synchronized void recordFailure(
            ForecastKind kind, ForecastKey key, ZonedDateTime failedAt, @Nullable ZonedDateTime retryNotBefore) {
        if (failing) {
            return;
        }
        RowKey rowKey = new RowKey(kind, key);
        CachedForecast<?> current = rows.get(rowKey);
        rows.put(rowKey, withFailure(current, failedAt, retryNotBefore));
        writes++;
    }

    private static <T> CachedForecast<T> withFailure(
            @Nullable CachedForecast<T> current, ZonedDateTime failedAt, @Nullable ZonedDateTime retryNotBefore) {
        return new CachedForecast<>(current == null ? null : current.saved(), failedAt, retryNotBefore);
    }

    private <T> void save(ForecastKind kind, ForecastKey key, CachedForecast.Saved<T> saved) {
        if (failing) {
            return;
        }
        RowKey rowKey = new RowKey(kind, key);
        CachedForecast<?> current = rows.get(rowKey);
        rows.put(
                rowKey,
                new CachedForecast<>(
                        saved,
                        current == null ? null : current.lastFailedAt(),
                        current == null ? null : current.retryNotBefore()));
        writes++;
    }

    @SuppressWarnings("unchecked") // 種類ごとに同じ系列の型だけを入れている
    private <T> Optional<CachedForecast<T>> find(ForecastKind kind, ForecastKey key) {
        if (failing) {
            return Optional.empty();
        }
        return Optional.ofNullable((CachedForecast<T>) rows.get(new RowKey(kind, key)));
    }
}
