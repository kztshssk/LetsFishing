package com.letsfishing.conditions.adapter.out.persistence;

import com.letsfishing.conditions.application.TideStationRepository;
import com.letsfishing.conditions.domain.TideStation;
import java.util.List;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Component;
import org.springframework.transaction.TransactionException;

/**
 * 出力 port {@link TideStationRepository} の JPA による実装。{@code tide_station} テーブルだけを読む（要件 4.7）。
 *
 * <ul>
 *   <li>表は気象庁の一覧表の表記どおりの度・分で持ち、{@link TideStation#ofDegreesMinutes} で度に換算して返す
 *   <li>表は毎回読む（約 240 件）。運用者が表を更新すれば、プログラムを変えずにすぐ反映される
 *   <li><b>DB の失敗は例外にしない</b>: {@link DataAccessException}（と、接続できずにトランザクションを始められないときの {@link TransactionException}）を捕まえて WARN を 1 回出し、{@link #findAll()} は
 *       {@link Optional#empty()}（空のマスタの空の一覧と区別する）、{@link #findByCode} は空にする（要件 5.2、8.2、error-handling.md）
 * </ul>
 */
@Component
public class TideStationAdapter implements TideStationRepository {

    private static final Logger log = LoggerFactory.getLogger(TideStationAdapter.class);

    private final TideStationJpaRepository jpaRepository;

    TideStationAdapter(TideStationJpaRepository jpaRepository) {
        this.jpaRepository = jpaRepository;
    }

    @Override
    public Optional<List<TideStation>> findAll() {
        List<TideStationJpaEntity> rows;
        try {
            rows = jpaRepository.findAll();
        } catch (DataAccessException | TransactionException e) {
            log.warn(
                    "Tide station master read failed, continuing without stations: detail={}",
                    PersistenceFailures.detail(e));
            return Optional.empty();
        }
        return Optional.of(rows.stream().map(TideStationAdapter::toDomain).toList());
    }

    @Override
    public Optional<TideStation> findByCode(String code) {
        try {
            return jpaRepository.findById(code).map(TideStationAdapter::toDomain);
        } catch (DataAccessException | TransactionException e) {
            log.warn(
                    "Tide station master read failed, continuing without station: code={} detail={}",
                    code,
                    PersistenceFailures.detail(e));
            return Optional.empty();
        }
    }

    private static TideStation toDomain(TideStationJpaEntity entity) {
        return TideStation.ofDegreesMinutes(
                entity.getCode(),
                entity.getName(),
                entity.getLatitudeDeg(),
                entity.getLatitudeMin(),
                entity.getLongitudeDeg(),
                entity.getLongitudeMin());
    }
}
