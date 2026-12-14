package com.letsfishing.spots.adapter.out.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * {@code spot} テーブルの行（V1__create_spot.sql）。アダプタの外に出さず、ドメインとの変換は {@link SpotPersistenceAdapter} で行う。
 *
 * <p>識別子はアプリで決めるので、保存は Spring Data の merge（読み出してから INSERT か UPDATE）になる。
 */
@Entity
@Table(name = "spot")
class SpotJpaEntity {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @Column(name = "name", nullable = false, length = 50)
    private String name;

    @Column(name = "latitude", nullable = false)
    private double latitude;

    @Column(name = "longitude", nullable = false)
    private double longitude;

    /** {@code SpotType} の定数名。 */
    @Column(name = "spot_type", nullable = false, length = 20)
    private String spotType;

    /** 列が smallint なので short で持つ（ddl-auto=validate で型を照合する）。 */
    @Column(name = "seaward_bearing_deg", nullable = false)
    private short seawardBearingDeg;

    @Column(name = "memo", length = 1000)
    private @Nullable String memo;

    @Column(name = "comparison_target", nullable = false)
    private boolean comparisonTarget;

    @Column(name = "tide_station_code", length = 2)
    private @Nullable String tideStationCode;

    /** JPA のための構築子。 */
    protected SpotJpaEntity() {}

    SpotJpaEntity(
            UUID id,
            String name,
            double latitude,
            double longitude,
            String spotType,
            short seawardBearingDeg,
            @Nullable String memo,
            boolean comparisonTarget,
            @Nullable String tideStationCode) {
        this.id = id;
        this.name = name;
        this.latitude = latitude;
        this.longitude = longitude;
        this.spotType = spotType;
        this.seawardBearingDeg = seawardBearingDeg;
        this.memo = memo;
        this.comparisonTarget = comparisonTarget;
        this.tideStationCode = tideStationCode;
    }

    UUID getId() {
        return id;
    }

    String getName() {
        return name;
    }

    double getLatitude() {
        return latitude;
    }

    double getLongitude() {
        return longitude;
    }

    String getSpotType() {
        return spotType;
    }

    short getSeawardBearingDeg() {
        return seawardBearingDeg;
    }

    @Nullable
    String getMemo() {
        return memo;
    }

    boolean isComparisonTarget() {
        return comparisonTarget;
    }

    @Nullable
    String getTideStationCode() {
        return tideStationCode;
    }
}
