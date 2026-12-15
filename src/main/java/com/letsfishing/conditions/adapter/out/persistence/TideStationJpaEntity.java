package com.letsfishing.conditions.adapter.out.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * {@code tide_station} テーブルの行（V3__create_tide_station.sql）。気象庁の一覧表の表記どおりの度・分を持つ。元にした年版の列（source_year）は使わないので写さない。アダプタの外に出さず、度への換算は {@link TideStationAdapter} で行う。
 *
 * <p>読み出しだけに使う。マスタの更新は運用者が SQL で行う（docs/operations/tide-stations.md）。整数の列は smallint なので short で持つ（ddl-auto=validate で型を照合する）。
 */
@Entity
@Table(name = "tide_station")
class TideStationJpaEntity {

    @Id
    @Column(name = "code", nullable = false, length = 2)
    private String code;

    @Column(name = "name", nullable = false, length = 50)
    private String name;

    @Column(name = "latitude_deg", nullable = false)
    private short latitudeDeg;

    @Column(name = "latitude_min", nullable = false)
    private short latitudeMin;

    @Column(name = "longitude_deg", nullable = false)
    private short longitudeDeg;

    @Column(name = "longitude_min", nullable = false)
    private short longitudeMin;

    /** JPA のための構築子。 */
    protected TideStationJpaEntity() {}

    String getCode() {
        return code;
    }

    String getName() {
        return name;
    }

    short getLatitudeDeg() {
        return latitudeDeg;
    }

    short getLatitudeMin() {
        return latitudeMin;
    }

    short getLongitudeDeg() {
        return longitudeDeg;
    }

    short getLongitudeMin() {
        return longitudeMin;
    }
}
