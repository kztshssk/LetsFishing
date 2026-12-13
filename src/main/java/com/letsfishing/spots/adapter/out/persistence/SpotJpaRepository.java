package com.letsfishing.spots.adapter.out.persistence;

import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

/** {@code spot} テーブルの Spring Data のリポジトリ。アダプタの外では使わない。 */
interface SpotJpaRepository extends JpaRepository<SpotJpaEntity, UUID> {

    boolean existsByName(String name);

    boolean existsByNameAndIdNot(String name, UUID id);
}
