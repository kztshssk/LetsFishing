package com.letsfishing.conditions.adapter.out.persistence;

import org.springframework.data.jpa.repository.JpaRepository;

/** {@code tide_station} テーブルの Spring Data のリポジトリ。アダプタの外では使わない。読み出しだけに使う。 */
interface TideStationJpaRepository extends JpaRepository<TideStationJpaEntity, String> {}
