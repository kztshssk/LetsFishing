package com.letsfishing.conditions.application;

import com.letsfishing.conditions.SourceProblem;
import com.letsfishing.conditions.StationSelection;
import com.letsfishing.conditions.TideStationRef;
import com.letsfishing.conditions.domain.NearestStationSelector;
import com.letsfishing.conditions.domain.TideStation;
import com.letsfishing.conditions.domain.TideTableParser;
import com.letsfishing.conditions.domain.TideTableResult;
import com.letsfishing.conditions.domain.TideTableYear;
import com.letsfishing.core.Coordinates;
import java.time.Clock;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * 観測地点を決め、期間に必要な年の気象庁の潮位表を保存結果か外部から得て解析する（要件 4.1、4.2、4.3、4.4、7.4、7.5）。
 *
 * <p>観測地点の決め方（design「潮汐の決め方」）:
 *
 * <ul>
 *   <li>地点コードの指定があればそれを使う（{@code SPECIFIED}）。マスタにあれば名称・座標・距離を付け、なければ（マスタの読み出しの失敗を含む）地点記号だけで使う
 *   <li>指定がなければ、上限距離の内の最寄りの地点（{@code NEAREST}）。なければ地点なし（{@code NO_STATION_NEARBY}）。マスタを読めなければ地点なし（{@code
 *       UPSTREAM_ERROR}）
 * </ul>
 *
 * <p>年ごと（期間が年をまたげば 2 年分）に、次の順で潮位表を得る。
 *
 * <ol>
 *   <li>保存した本文があれば、取得せずにそれを使う（地点・年ごとに 1 回だけ取得する）。読めない本文は保存結果なしとして扱う
 *   <li>掲載なしの記録が記録期間（既定 24 時間）の内なら取得しない（{@link SourceProblem#NOT_PUBLISHED}）
 *   <li>失敗の直後で控える期間の内なら取得しない（{@link SourceProblem#BACKING_OFF}）
 *   <li>外部から取得する。解析できた本文は保存して使う。404 は掲載なしとして記録する。その他の失敗と形式の誤り（{@link SourceProblem#MALFORMED_RESPONSE}）は失敗時刻を記録する
 * </ol>
 *
 * <p>期間ちょうどで期間切れとする。要求の中ではリトライしない。キャッシュと観測地点マスタの読み書きの失敗は出力 port が「なし」「何もしない」に変える（error-handling.md）。
 */
public final class TideTableSource {

    private static final Logger log = LoggerFactory.getLogger(TideTableSource.class);

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");

    private final TideTableFetcher fetcher;
    private final TideTableCache cache;
    private final TideStationRepository stations;
    private final ConditionsSettings settings;
    private final Clock clock;

    /**
     * @param fetcher 潮位表の取得
     * @param cache 潮位表の保存
     * @param stations 観測地点マスタ
     * @param settings 掲載なしの記録期間・控える期間・上限距離
     * @param clock 現在時刻
     */
    public TideTableSource(
            TideTableFetcher fetcher,
            TideTableCache cache,
            TideStationRepository stations,
            ConditionsSettings settings,
            Clock clock) {
        this.fetcher = Objects.requireNonNull(fetcher, "fetcher must not be null");
        this.cache = Objects.requireNonNull(cache, "cache must not be null");
        this.stations = Objects.requireNonNull(stations, "stations must not be null");
        this.settings = Objects.requireNonNull(settings, "settings must not be null");
        this.clock = Objects.requireNonNull(clock, "clock must not be null");
    }

    /**
     * 観測地点と、期間に必要な年の潮位表を返す。
     *
     * @param location 要求の座標（最寄りの地点の選択と距離の起点）
     * @param stationCode 指定の地点コード。なければ null（検証済みであること）
     * @param from 要求の期間の開始日（含む）
     * @param to 要求の期間の終了日（含む）
     * @return 地点の情報、選ばれ方、得られた年の潮位表、得られなかった理由（最初の年のもの）、取得時刻（最も古いもの）
     * @throws IllegalArgumentException 開始日が終了日より後のとき
     */
    public TideTableResult get(Coordinates location, @Nullable String stationCode, LocalDate from, LocalDate to) {
        Objects.requireNonNull(location, "location must not be null");
        Objects.requireNonNull(from, "from must not be null");
        Objects.requireNonNull(to, "to must not be null");
        if (from.isAfter(to)) {
            throw new IllegalArgumentException("from must not be after to: " + from + " > " + to);
        }

        TideStationRef station;
        StationSelection selection;
        if (stationCode != null) {
            station = stations.findByCode(stationCode)
                    .map(found -> found.toRef(location))
                    .orElseGet(() -> new TideStationRef(stationCode, null, null, null));
            selection = StationSelection.SPECIFIED;
        } else {
            Optional<List<TideStation>> all = stations.findAll();
            if (all.isEmpty()) {
                return noStation(SourceProblem.UPSTREAM_ERROR);
            }
            Optional<TideStationRef> nearest =
                    NearestStationSelector.select(location, all.get(), settings.stationMaxDistanceKm());
            if (nearest.isEmpty()) {
                return noStation(SourceProblem.NO_STATION_NEARBY);
            }
            station = nearest.get();
            selection = StationSelection.NEAREST;
        }

        ZonedDateTime now = ZonedDateTime.now(clock).withZoneSameInstant(TOKYO);
        List<TideTableYear> years = new ArrayList<>();
        SourceProblem unavailableReason = null;
        ZonedDateTime fetchedAt = null;
        for (int year = from.getYear(); year <= to.getYear(); year++) {
            switch (yearTable(station.code(), year, now)) {
                case YearResult.Table table -> {
                    years.add(table.year());
                    if (fetchedAt == null || table.fetchedAt().isBefore(fetchedAt)) {
                        fetchedAt = table.fetchedAt();
                    }
                }
                case YearResult.Unavailable unavailable -> {
                    if (unavailableReason == null) {
                        unavailableReason = unavailable.reason();
                    }
                }
            }
        }
        return new TideTableResult(station, selection, years, unavailableReason, fetchedAt);
    }

    private static TideTableResult noStation(SourceProblem reason) {
        return new TideTableResult(null, StationSelection.NONE, List.of(), reason, null);
    }

    /** 1 地点・1 年分の潮位表の結果。 */
    private sealed interface YearResult {

        record Table(TideTableYear year, ZonedDateTime fetchedAt) implements YearResult {}

        record Unavailable(SourceProblem reason) implements YearResult {}
    }

    private YearResult yearTable(String stationCode, int year, ZonedDateTime now) {
        Optional<CachedTideTable> cached = cache.find(stationCode, year);
        if (cached.isPresent()) {
            switch (cached.get()) {
                case CachedTideTable.Found found -> {
                    Optional<TideTableYear> parsed = parse(found.text(), stationCode, year, "cached");
                    if (parsed.isPresent()) {
                        return new YearResult.Table(parsed.get(), found.fetchedAt());
                    }
                    // 読めない本文は保存結果なしとして取り直す
                }
                case CachedTideTable.NotPublished notPublished -> {
                    if (now.isBefore(notPublished.checkedAt().plus(settings.tideNotFoundTtl()))) {
                        return new YearResult.Unavailable(SourceProblem.NOT_PUBLISHED);
                    }
                }
                case CachedTideTable.Failed failed -> {
                    if (now.isBefore(failed.failedAt().plus(settings.failureBackoff()))) {
                        return new YearResult.Unavailable(SourceProblem.BACKING_OFF);
                    }
                }
            }
        }
        return switch (fetcher.fetch(stationCode, year)) {
            case TideTableFetcher.TideTableFetch.Found found -> {
                Optional<TideTableYear> parsed = parse(found.text(), stationCode, year, "fetched");
                if (parsed.isEmpty()) {
                    cache.recordFailure(stationCode, year, now);
                    yield new YearResult.Unavailable(SourceProblem.MALFORMED_RESPONSE);
                }
                cache.saveFound(stationCode, year, found.text(), found.fetchedAt());
                yield new YearResult.Table(parsed.get(), found.fetchedAt());
            }
            case TideTableFetcher.TideTableFetch.NotPublished notPublished -> {
                cache.saveNotPublished(stationCode, year, now);
                yield new YearResult.Unavailable(SourceProblem.NOT_PUBLISHED);
            }
            case TideTableFetcher.TideTableFetch.Failed failed -> {
                cache.recordFailure(stationCode, year, now);
                yield new YearResult.Unavailable(failed.reason());
            }
        };
    }

    /** 解析する。形式の誤り（別の年の潮位表を含む）なら WARN を出して空。 */
    private static Optional<TideTableYear> parse(String text, String stationCode, int year, String origin) {
        try {
            TideTableYear parsed = TideTableParser.parse(text, stationCode);
            if (parsed.year() != year) {
                throw new IllegalArgumentException("tide table year " + parsed.year() + " differs from " + year);
            }
            return Optional.of(parsed);
        } catch (IllegalArgumentException e) {
            log.warn(
                    "JMA tide table is malformed: source=jma-tide-table reason={} origin={} station={} year={} detail={}",
                    SourceProblem.MALFORMED_RESPONSE,
                    origin,
                    stationCode,
                    year,
                    e.getMessage());
            return Optional.empty();
        }
    }
}
