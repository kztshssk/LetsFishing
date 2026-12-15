package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;
import org.jmolecules.architecture.hexagonal.SecondaryPort;

/** 海洋予報の取得の出力 port。失敗は例外にせず {@link FetchResult.Failed} で返す（要件 8.2）。接続先は差し替えられる（要件 10.4）。 */
@SecondaryPort
public interface MarineForecastFetcher {

    /**
     * 波・うねりと海面高度（{@code sea_level_height_msl}）を 1 回でまとめて取る。格子点の座標を含む。
     *
     * @param location 座標
     * @param startDate 開始日（含む、Asia/Tokyo）
     * @param endDate 終了日（含む、Asia/Tokyo）
     * @return 取得できた系列、またはできなかった理由
     */
    FetchResult<MarineSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate);
}
