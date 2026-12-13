package com.letsfishing.spots.adapter.out.persistence;

import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotStorageException;
import com.letsfishing.spots.application.SpotRepository;
import com.letsfishing.spots.domain.Spot;
import com.letsfishing.spots.domain.SpotName;
import com.letsfishing.spots.domain.TideStationCode;
import java.util.List;
import java.util.Optional;
import org.hibernate.exception.ConstraintViolationException;
import org.jspecify.annotations.Nullable;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Component;

/**
 * 出力 port {@link SpotRepository} の JPA による実装。{@code spot} テーブルだけを読み書きする。
 *
 * <ul>
 *   <li>読み出した行は {@link Spot#restore} でドメインに戻す（業務ルールは再検査しない）
 *   <li>保存は {@code saveAndFlush} で SQL をすぐに流し、一意制約の違反をこのアダプタの中で業務例外に変える
 *   <li>読み出しの失敗は変換しない（想定外の失敗として共通のハンドラで扱う）
 * </ul>
 *
 * <p>例外は上に投げ直すだけなので、ここではログを出さない（error-handling.md の「1 回だけ出す」）。
 */
@Component
public class SpotPersistenceAdapter implements SpotRepository {

    /** 名前の一意制約（V1__create_spot.sql）。 */
    static final String NAME_UNIQUE_CONSTRAINT = "spot_name_key";

    private final SpotJpaRepository jpaRepository;

    SpotPersistenceAdapter(SpotJpaRepository jpaRepository) {
        this.jpaRepository = jpaRepository;
    }

    @Override
    public List<Spot> findAll() {
        return jpaRepository.findAll().stream()
                .map(SpotPersistenceAdapter::toDomain)
                .toList();
    }

    @Override
    public Optional<Spot> findById(SpotId id) {
        return jpaRepository.findById(id.value()).map(SpotPersistenceAdapter::toDomain);
    }

    @Override
    public boolean existsByName(SpotName name, @Nullable SpotId excluding) {
        return excluding == null
                ? jpaRepository.existsByName(name.value())
                : jpaRepository.existsByNameAndIdNot(name.value(), excluding.value());
    }

    @Override
    public void save(Spot spot) {
        try {
            jpaRepository.saveAndFlush(toEntity(spot));
        } catch (DataIntegrityViolationException e) {
            if (isNameUniqueViolation(e)) {
                throw new DuplicateSpotNameException(spot.name().value());
            }
            throw new SpotStorageException("failed to save spot: " + spot.id().value(), e);
        } catch (DataAccessException e) {
            throw new SpotStorageException("failed to save spot: " + spot.id().value(), e);
        }
    }

    @Override
    public boolean deleteById(SpotId id) {
        if (!jpaRepository.existsById(id.value())) {
            return false;
        }
        jpaRepository.deleteById(id.value());
        return true;
    }

    private static boolean isNameUniqueViolation(DataIntegrityViolationException e) {
        for (Throwable cause = e; cause != null; cause = cause.getCause()) {
            if (cause instanceof ConstraintViolationException violation) {
                return NAME_UNIQUE_CONSTRAINT.equalsIgnoreCase(violation.getConstraintName());
            }
        }
        return false;
    }

    private static Spot toDomain(SpotJpaEntity entity) {
        return Spot.restore(
                entity.getId(),
                entity.getName(),
                entity.getLatitude(),
                entity.getLongitude(),
                entity.getSpotType(),
                entity.getSeawardBearingDeg(),
                entity.getMemo(),
                entity.isComparisonTarget(),
                entity.getTideStationCode());
    }

    private static SpotJpaEntity toEntity(Spot spot) {
        TideStationCode tideStationCode = spot.tideStationCode();
        return new SpotJpaEntity(
                spot.id().value(),
                spot.name().value(),
                spot.location().latitude(),
                spot.location().longitude(),
                spot.type().name(),
                (short) spot.seawardBearing().valueDeg(),
                spot.memo(),
                spot.comparisonTarget(),
                tideStationCode == null ? null : tideStationCode.value());
    }
}
