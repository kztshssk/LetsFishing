package com.letsfishing.conditions;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.letsfishing.core.Coordinates;
import java.net.URI;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

class ConditionsRecordsTest {

    private static final ZoneId TOKYO = ZoneId.of("Asia/Tokyo");
    private static final Coordinates LOCATION = new Coordinates(35.13, 139.62);
    private static final LocalDate DAY = LocalDate.of(2026, 12, 16);
    private static final ZonedDateTime MIDNIGHT = DAY.atStartOfDay(TOKYO);

    @Test
    void 結果の形式の版は1である() {
        assertThat(MarineConditions.SCHEMA_VERSION).isEqualTo("1");
    }

    @Test
    void 要求は地点コードがなければnullで表す() {
        ConditionsQuery query = new ConditionsQuery(LOCATION, DAY, DAY.plusDays(1), null);

        assertThat(query.location()).isEqualTo(LOCATION);
        assertThat(query.startDate()).isEqualTo(DAY);
        assertThat(query.endDate()).isEqualTo(DAY.plusDays(1));
        assertThat(query.tideStationCode()).isNull();
    }

    @Test
    void 時間別の値はすべて値なしをnullで表せる() {
        HourlyConditions hourly =
                new HourlyConditions(MIDNIGHT, null, null, null, null, null, null, null, null, null, null, null, null);

        assertThat(hourly.time()).isEqualTo(MIDNIGHT);
        assertThat(hourly.windSpeedMs()).isNull();
        assertThat(hourly.windDirectionDeg()).isNull();
        assertThat(hourly.windGustMs()).isNull();
        assertThat(hourly.precipitationMm()).isNull();
        assertThat(hourly.weatherCode()).isNull();
        assertThat(hourly.waveHeightM()).isNull();
        assertThat(hourly.waveDirectionDeg()).isNull();
        assertThat(hourly.wavePeriodS()).isNull();
        assertThat(hourly.swellWaveHeightM()).isNull();
        assertThat(hourly.swellWaveDirectionDeg()).isNull();
        assertThat(hourly.swellWavePeriodS()).isNull();
        assertThat(hourly.tideCm()).isNull();
    }

    @Test
    void 日別の値は満干のリストを変更できない形で持ち日の出入りの値なしをnullで表す() {
        List<TideEvent> highs = new ArrayList<>(List.of(new TideEvent(MIDNIGHT.plusHours(5), 152.0)));
        DailyConditions daily = new DailyConditions(DAY, highs, List.of(), false, null, null, 25.3, TidePhase.OOSHIO);
        highs.clear();

        assertThat(daily.highTides()).containsExactly(new TideEvent(MIDNIGHT.plusHours(5), 152.0));
        assertThat(daily.lowTides()).isEmpty();
        assertThat(daily.sunrise()).isNull();
        assertThat(daily.sunset()).isNull();
        assertThat(daily.moonAgeDays()).isEqualTo(25.3);
        assertThat(daily.tidePhase()).isEqualTo(TidePhase.OOSHIO);
        assertThatThrownBy(() -> daily.lowTides().add(new TideEvent(MIDNIGHT, 10.0)))
                .isInstanceOf(UnsupportedOperationException.class);
    }

    @Test
    void 結果は要求の内容を含みリストを変更できない形で持つ() {
        ConditionsQuery query = new ConditionsQuery(LOCATION, DAY, DAY, "QS");
        SourceStatus ok = new SourceStatus(SourceState.OK, MIDNIGHT, false, null);
        SourceStatus missing = new SourceStatus(SourceState.MISSING, null, false, SourceProblem.TIMEOUT);
        WaveGrid waveGrid = new WaveGrid(null, null, false);
        TideInfo tide =
                new TideInfo(TideSource.NONE, null, null, StationSelection.NONE, SourceProblem.NO_STATION_NEARBY);
        Attribution attribution = new Attribution(
                "Open-Meteo", "Weather data by Open-Meteo.com", URI.create("https://open-meteo.com/"), "CC BY 4.0");
        List<HourlyConditions> hourly = new ArrayList<>();
        List<Attribution> attributions = new ArrayList<>(List.of(attribution));

        MarineConditions conditions = new MarineConditions(
                MarineConditions.SCHEMA_VERSION,
                query,
                hourly,
                List.of(),
                new SourceStatuses(ok, missing, missing),
                waveGrid,
                tide,
                attributions);
        attributions.clear();

        assertThat(conditions.schemaVersion()).isEqualTo("1");
        assertThat(conditions.query()).isEqualTo(query);
        assertThat(conditions.query().tideStationCode()).isEqualTo("QS");
        assertThat(conditions.statuses().waves().problem()).isEqualTo(SourceProblem.TIMEOUT);
        assertThat(conditions.statuses().waves().fetchedAt()).isNull();
        assertThat(conditions.attributions()).containsExactly(attribution);
        assertThatThrownBy(() -> conditions
                        .hourly()
                        .add(new HourlyConditions(
                                MIDNIGHT, null, null, null, null, null, null, null, null, null, null, null, null)))
                .isInstanceOf(UnsupportedOperationException.class);
        assertThatThrownBy(() -> conditions.daily().clear()).isInstanceOf(UnsupportedOperationException.class);
    }

    @Test
    void 潮汐の情報と観測地点はマスタにない指定コードを名称と座標なしで表せる() {
        TideStationRef station = new TideStationRef("Z9", null, null, null);
        TideInfo tide = new TideInfo(
                TideSource.OPEN_METEO_SEA_LEVEL,
                TideDatum.MEAN_SEA_LEVEL,
                station,
                StationSelection.SPECIFIED,
                SourceProblem.NOT_PUBLISHED);

        assertThat(tide.station().code()).isEqualTo("Z9");
        assertThat(tide.station().name()).isNull();
        assertThat(tide.station().location()).isNull();
        assertThat(tide.station().distanceKm()).isNull();
        assertThat(tide.datum()).isEqualTo(TideDatum.MEAN_SEA_LEVEL);
        assertThat(tide.fallbackReason()).isEqualTo(SourceProblem.NOT_PUBLISHED);
    }

    @Test
    void 波の格子点は座標と距離kmと遠方の警告を持つ() {
        Coordinates gridPoint = new Coordinates(35.1, 139.6);

        WaveGrid waveGrid = new WaveGrid(gridPoint, 6.2, true);

        assertThat(waveGrid.gridPoint()).isEqualTo(gridPoint);
        assertThat(waveGrid.distanceKm()).isEqualTo(6.2);
        assertThat(waveGrid.farFromLocation()).isTrue();
    }

    @Test
    void 出典はライセンスがなければnullで表す() {
        Attribution attribution = new Attribution("JMA", "気象庁 潮位表", URI.create("https://www.data.jma.go.jp/"), null);

        assertThat(attribution.source()).isEqualTo("JMA");
        assertThat(attribution.link()).isEqualTo(URI.create("https://www.data.jma.go.jp/"));
        assertThat(attribution.license()).isNull();
    }
}
