package com.letsfishing.conditions.application;

import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.core.Coordinates;
import java.time.LocalDate;

/** テスト用の {@link MarineForecastFetcher}。振る舞いは {@link FakeForecastFetcher} を参照。 */
final class FakeMarineForecastFetcher extends FakeForecastFetcher<MarineSeries> implements MarineForecastFetcher {

    @Override
    public FetchResult<MarineSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate) {
        return next(location, startDate, endDate);
    }
}
