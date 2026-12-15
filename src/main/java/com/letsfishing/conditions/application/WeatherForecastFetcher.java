package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.WeatherSeries;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/** 気象予報の取得の出力 port。失敗は例外にせず {@link FetchResult.Failed} で返す（要件 8.2）。接続先は差し替えられる（要件 10.4）。 */
@SecondaryPort
public interface WeatherForecastFetcher {

    /**
     * 風・降水・天気の時間別の予報を、1 回の呼び出しで全変数まとめて取る。
     *
     * @param location 座標
     * @param startDate 開始日（含む、Asia/Tokyo）
     * @param endDate 終了日（含む、Asia/Tokyo）
     * @return 取得できた系列、またはできなかった理由
     */
    FetchResult<WeatherSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate);
}
