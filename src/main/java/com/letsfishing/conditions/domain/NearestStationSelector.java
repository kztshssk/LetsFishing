package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.core.Coordinates;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;

/**
 * 指定座標に最も近い潮位観測地点を、上限距離つきで選ぶ（要件 4.2、4.3）。
 *
 * <p>上限ちょうどの距離の地点は選ぶ（上限より遠い地点だけを除く）。同じ距離の地点が複数あれば、マスタの読み出し順によらず同じ結果になるよう地点記号の昇順で先の地点を選ぶ。
 */
public final class NearestStationSelector {

    private NearestStationSelector() {}

    /**
     * 最寄りの観測地点を選ぶ。
     *
     * @param origin 指定座標
     * @param stations 観測地点マスタの全件
     * @param maxDistanceKm 選択上限距離（km）。正の有限の数
     * @return 選んだ地点（起点からの距離つき）。地点がない、または最寄りでも上限より遠ければ空
     * @throws IllegalArgumentException 上限距離が正の有限の数でないとき
     */
    public static Optional<TideStationRef> select(
            Coordinates origin, List<TideStation> stations, double maxDistanceKm) {
        if (!Double.isFinite(maxDistanceKm) || maxDistanceKm <= 0) {
            throw new IllegalArgumentException("maxDistanceKm must be a finite positive number: " + maxDistanceKm);
        }
        return stations.stream()
                .map(station -> new Candidate(station, GeoDistance.distanceKm(origin, station.location())))
                .filter(candidate -> candidate.distanceKm() <= maxDistanceKm)
                .min(Comparator.comparingDouble(Candidate::distanceKm)
                        .thenComparing(candidate -> candidate.station().code()))
                .map(candidate -> new TideStationRef(
                        candidate.station().code(),
                        candidate.station().name(),
                        candidate.station().location(),
                        candidate.distanceKm()));
    }

    private record Candidate(TideStation station, double distanceKm) {}
}
