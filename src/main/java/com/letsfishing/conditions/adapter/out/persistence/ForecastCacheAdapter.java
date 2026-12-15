package com.letsfishing.conditions.adapter.out.persistence;

import com.letsfishing.conditions.application.CachedForecast;
import com.letsfishing.conditions.application.ForecastCache;
import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.AppTime;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.Optional;
import java.util.function.Function;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Component;
import org.springframework.transaction.TransactionException;

/**
 * 出力 port {@link ForecastCache} の JPA による実装。{@code forecast_cache} テーブルだけを読み書きする（要件 7.1、7.7）。
 *
 * <ul>
 *   <li>系列は {@link SeriesJson} で JSON の文字列にして保存する。読めない JSON は「保存結果なし」として扱う（失敗の記録は返す）
 *   <li>保存は保存結果の列だけを、失敗の記録は失敗の記録の列だけを上書きする（互いに消さない）
 *   <li>時刻は瞬間として保存し、{@link AppTime#ZONE} の時刻で返す
 *   <li><b>DB の失敗は例外にしない</b>: キャッシュは作り直せるデータなので、{@link DataAccessException}（と、接続できずにトランザクションを始められないときの {@link TransactionException}）を捕まえて WARN を 1
 *       回出し、読み出しは「なし」、書き込みは何もしない（要件 8.2、error-handling.md）
 * </ul>
 *
 * <p>ログには系列の JSON の本文を出さない（例外の型の名前だけを出す）。
 */
@Component
public class ForecastCacheAdapter implements ForecastCache {

    private static final Logger log = LoggerFactory.getLogger(ForecastCacheAdapter.class);

    private final ForecastCacheJpaRepository jpaRepository;

    ForecastCacheAdapter(ForecastCacheJpaRepository jpaRepository) {
        this.jpaRepository = jpaRepository;
    }

    @Override
    public Optional<CachedForecast<WeatherSeries>> findWeather(ForecastKey key) {
        return find(ForecastKind.WEATHER, key, SeriesJson::readWeather);
    }

    @Override
    public Optional<CachedForecast<MarineSeries>> findMarine(ForecastKey key) {
        return find(ForecastKind.MARINE, key, SeriesJson::readMarine);
    }

    @Override
    public void saveWeather(ForecastKey key, WeatherSeries series, LocalDate windowStart, ZonedDateTime fetchedAt) {
        save(ForecastKind.WEATHER, key, SeriesJson.write(series), windowStart, fetchedAt);
    }

    @Override
    public void saveMarine(ForecastKey key, MarineSeries series, LocalDate windowStart, ZonedDateTime fetchedAt) {
        save(ForecastKind.MARINE, key, SeriesJson.write(series), windowStart, fetchedAt);
    }

    @Override
    public void recordFailure(
            ForecastKind kind, ForecastKey key, ZonedDateTime failedAt, @Nullable ZonedDateTime retryNotBefore) {
        try {
            jpaRepository.upsertFailure(
                    kind.name(),
                    key.latitudeKey(),
                    key.longitudeKey(),
                    failedAt.toInstant(),
                    retryNotBefore == null ? null : retryNotBefore.toInstant());
        } catch (DataAccessException | TransactionException e) {
            warnDatabaseFailure("record failure", kind, key, e);
        }
    }

    private void save(
            ForecastKind kind, ForecastKey key, String payload, LocalDate windowStart, ZonedDateTime fetchedAt) {
        try {
            jpaRepository.upsertSaved(
                    kind.name(), key.latitudeKey(), key.longitudeKey(), windowStart, fetchedAt.toInstant(), payload);
        } catch (DataAccessException | TransactionException e) {
            warnDatabaseFailure("save", kind, key, e);
        }
    }

    private <T> Optional<CachedForecast<T>> find(ForecastKind kind, ForecastKey key, Function<String, T> reader) {
        Optional<ForecastCacheJpaEntity> row;
        try {
            row = jpaRepository.findById(
                    new ForecastCacheJpaEntity.Key(kind.name(), key.latitudeKey(), key.longitudeKey()));
        } catch (DataAccessException | TransactionException e) {
            warnDatabaseFailure("read", kind, key, e);
            return Optional.empty();
        }
        return row.flatMap(entity -> toCached(entity, kind, key, reader));
    }

    private static <T> Optional<CachedForecast<T>> toCached(
            ForecastCacheJpaEntity entity, ForecastKind kind, ForecastKey key, Function<String, T> reader) {
        CachedForecast.Saved<T> saved = toSaved(entity, kind, key, reader);
        ZonedDateTime lastFailedAt = toZoned(entity.getLastFailedAt());
        ZonedDateTime retryNotBefore = toZoned(entity.getRetryNotBefore());
        if (saved == null && lastFailedAt == null && retryNotBefore == null) {
            return Optional.empty();
        }
        return Optional.of(new CachedForecast<>(saved, lastFailedAt, retryNotBefore));
    }

    private static <T> CachedForecast.@Nullable Saved<T> toSaved(
            ForecastCacheJpaEntity entity, ForecastKind kind, ForecastKey key, Function<String, T> reader) {
        String payload = entity.getPayload();
        LocalDate windowStart = entity.getWindowStart();
        ZonedDateTime fetchedAt = toZoned(entity.getFetchedAt());
        if (payload == null || windowStart == null || fetchedAt == null) {
            return null;
        }
        try {
            return new CachedForecast.Saved<>(reader.apply(payload), windowStart, fetchedAt);
        } catch (IllegalArgumentException e) {
            log.warn(
                    "Forecast cache has unreadable payload, treated as not saved: kind={} key={},{} detail={}",
                    kind,
                    key.latitudeKey(),
                    key.longitudeKey(),
                    e.getCause() == null
                            ? e.getMessage()
                            : e.getCause().getClass().getSimpleName());
            return null;
        }
    }

    private static @Nullable ZonedDateTime toZoned(@Nullable Instant instant) {
        return instant == null ? null : instant.atZone(AppTime.ZONE);
    }

    private static void warnDatabaseFailure(String operation, ForecastKind kind, ForecastKey key, RuntimeException e) {
        log.warn(
                "Forecast cache {} failed, continuing without cache: kind={} key={},{} detail={}",
                operation,
                kind,
                key.latitudeKey(),
                key.longitudeKey(),
                detail(e));
    }

    /** 例外の型の名前だけを出す（SQL の例外のメッセージには値が入りうるため）。 */
    private static String detail(Exception e) {
        Throwable root = e;
        while (root.getCause() != null && root.getCause() != root) {
            root = root.getCause();
        }
        return root == e
                ? e.getClass().getSimpleName()
                : e.getClass().getSimpleName() + " caused by " + root.getClass().getSimpleName();
    }
}
