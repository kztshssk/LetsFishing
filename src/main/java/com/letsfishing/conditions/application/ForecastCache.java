package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.ForecastKey;
import com.letsfishing.conditions.domain.ForecastKind;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.conditions.domain.WeatherSeries;
import java.time.LocalDate;
import java.time.ZonedDateTime;
import java.util.Optional;
import org.jmolecules.architecture.hexagonal.SecondaryPort;
import org.jspecify.annotations.Nullable;

/**
 * 予報の保存と読み出し、失敗の記録の出力 port。種類と保存のキーごとに 1 件を持つ（要件 7.1、7.7）。
 *
 * <p><b>DB の失敗は例外にしない</b>: キャッシュは作り直せるデータなので、DB の失敗で要求全体を失敗させない（error-handling.md、要件 8.2）。実装は DB
 * の失敗を捕まえて WARN を 1 回出し、読み出しは「なし」（{@link Optional#empty()}）、書き込みは何もしない。読めない保存結果（形の変わった JSON など）も「なし」として扱う。
 */
@SecondaryPort
public interface ForecastCache {

    /**
     * 気象予報の保存結果と失敗の記録を返す。
     *
     * @return 記録がない、または DB の失敗なら空
     */
    Optional<CachedForecast<WeatherSeries>> findWeather(ForecastKey key);

    /**
     * 海洋予報の保存結果と失敗の記録を返す。
     *
     * @return 記録がない、または DB の失敗なら空
     */
    Optional<CachedForecast<MarineSeries>> findMarine(ForecastKey key);

    /**
     * 気象予報を保存する（同じキーは上書き）。DB の失敗なら何もしない。
     *
     * @param windowStart 保存する 4 日分の初日
     * @param fetchedAt 取得時刻
     */
    void saveWeather(ForecastKey key, WeatherSeries series, LocalDate windowStart, ZonedDateTime fetchedAt);

    /**
     * 海洋予報を保存する（同じキーは上書き）。DB の失敗なら何もしない。
     *
     * @param windowStart 保存する 4 日分の初日
     * @param fetchedAt 取得時刻
     */
    void saveMarine(ForecastKey key, MarineSeries series, LocalDate windowStart, ZonedDateTime fetchedAt);

    /**
     * 取得の失敗を記録する。保存結果は消さない。DB の失敗なら何もしない。
     *
     * @param failedAt 失敗した時刻
     * @param retryNotBefore これより前は問い合わせない時刻。なければ null
     */
    void recordFailure(
            ForecastKind kind, ForecastKey key, ZonedDateTime failedAt, @Nullable ZonedDateTime retryNotBefore);
}
