package com.letsfishing.spots.adapter.out.persistence;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.letsfishing.core.Coordinates;
import com.letsfishing.spots.DuplicateSpotNameException;
import com.letsfishing.spots.SpotDraft;
import com.letsfishing.spots.SpotId;
import com.letsfishing.spots.SpotStorageException;
import com.letsfishing.spots.SpotType;
import com.letsfishing.spots.domain.Spot;
import java.sql.SQLException;
import org.hibernate.exception.ConstraintViolationException;
import org.hibernate.exception.ConstraintViolationException.ConstraintKind;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.QueryTimeoutException;

/** 保存の失敗を出力 port の約束の例外に変えること、読み出しの失敗は変えないことを確かめる（要件 1.8、2.2）。 */
class SpotPersistenceAdapterFailureTest {

    private final SpotJpaRepository jpaRepository = mock(SpotJpaRepository.class);
    private final SpotPersistenceAdapter adapter = new SpotPersistenceAdapter(jpaRepository);

    private final Spot spot = Spot.register(
            SpotId.generate(),
            new SpotDraft("城ヶ島の堤防", new Coordinates(35.0, 139.0), SpotType.BREAKWATER, 180, null, true, null));

    @Test
    void 名前の一意制約の違反は重複の業務例外になる() {
        when(jpaRepository.saveAndFlush(any())).thenThrow(integrityViolation(ConstraintKind.UNIQUE, "spot_name_key"));

        assertThatThrownBy(() -> adapter.save(spot))
                .isInstanceOf(DuplicateSpotNameException.class)
                .hasMessageContaining("城ヶ島の堤防");
    }

    @Test
    void ほかの制約の違反は保存先の障害の例外になり原因を保つ() {
        DataIntegrityViolationException failure = integrityViolation(ConstraintKind.CHECK, "spot_latitude_check");
        when(jpaRepository.saveAndFlush(any())).thenThrow(failure);

        assertThatThrownBy(() -> adapter.save(spot))
                .isInstanceOf(SpotStorageException.class)
                .hasCause(failure);
    }

    @Test
    void 制約名がわからない整合性の違反は保存先の障害の例外になる() {
        DataIntegrityViolationException failure = new DataIntegrityViolationException("unknown");
        when(jpaRepository.saveAndFlush(any())).thenThrow(failure);

        assertThatThrownBy(() -> adapter.save(spot))
                .isInstanceOf(SpotStorageException.class)
                .hasCause(failure);
    }

    @Test
    void DBにつながらない保存の失敗は保存先の障害の例外になる() {
        DataAccessResourceFailureException failure = new DataAccessResourceFailureException("connection refused");
        when(jpaRepository.saveAndFlush(any())).thenThrow(failure);

        assertThatThrownBy(() -> adapter.save(spot))
                .isInstanceOf(SpotStorageException.class)
                .hasCause(failure);
    }

    @Test
    void 時間切れの保存の失敗は保存先の障害の例外になる() {
        QueryTimeoutException failure = new QueryTimeoutException("timeout");
        when(jpaRepository.saveAndFlush(any())).thenThrow(failure);

        assertThatThrownBy(() -> adapter.save(spot))
                .isInstanceOf(SpotStorageException.class)
                .hasCause(failure);
    }

    @Test
    void 読み出しの失敗は変換せずにそのまま上げる() {
        DataAccessResourceFailureException failure = new DataAccessResourceFailureException("connection refused");
        when(jpaRepository.findAll()).thenThrow(failure);

        assertThatThrownBy(adapter::findAll).isSameAs(failure);
    }

    private static DataIntegrityViolationException integrityViolation(ConstraintKind kind, String constraintName) {
        SQLException root = new SQLException("violation", "23505");
        return new DataIntegrityViolationException(
                "could not execute statement",
                new ConstraintViolationException("could not execute statement", root, kind, constraintName));
    }
}
