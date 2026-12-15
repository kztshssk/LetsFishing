package com.letsfishing.conditions.adapter.out.external;

import com.letsfishing.conditions.adapter.out.external.ExternalFailures.MalformedResponseException;
import com.letsfishing.conditions.adapter.out.external.OpenMeteoResponses.MarineForecast;
import com.letsfishing.conditions.adapter.out.external.OpenMeteoResponses.MarineHourly;
import com.letsfishing.conditions.application.FetchResult;
import com.letsfishing.conditions.application.MarineForecastFetcher;
import com.letsfishing.conditions.domain.MarineSeries;
import com.letsfishing.core.Coordinates;
import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import org.jspecify.annotations.Nullable;
import org.springframework.web.client.RestClient;
import org.springframework.web.util.UriComponentsBuilder;

/**
 * Open-Meteo の海洋予報の取得（{@link MarineForecastFetcher} の実装）。波・うねりと海面高度を 1 回の呼び出しでまとめて取り、
 * 応答が示す格子点の座標とともに系列に変える（要件 3.1、3.2）。
 *
 * <p>値なし（null）はそのまま保ち、0 や番兵値にしない。全時刻が値なしの応答も、格子点と全項目 null の系列として取得できたものにする（要件 3.4）。
 * 想定外の形式（格子点の座標がないか範囲外、必須の項目がない、配列の長さが合わない、時刻が読めない）はソース全体を
 * {@code MALFORMED_RESPONSE} にする（要件 8.5）。失敗は例外にせず {@link FetchResult.Failed} で返す（要件 8.2）。
 */
public class OpenMeteoMarineClient implements MarineForecastFetcher {

    /** ログに出すソース名。 */
    static final String SOURCE = "open-meteo-marine";

    private static final String HOURLY_VARIABLES = "wave_height,wave_direction,wave_period,"
            + "swell_wave_height,swell_wave_direction,swell_wave_period,sea_level_height_msl";

    private final String baseUrl;
    private final ExternalCall call;

    /**
     * @param restClient 時間切れを付けた外部 API 用の RestClient（{@code ConditionsConfig}）
     * @param baseUrl 接続先（{@code letsfishing.conditions.marine-base-url}）
     * @param timeout 接続と読み取りの時間切れ（{@code letsfishing.conditions.http-timeout}）
     * @param clock 取得時刻の基準
     */
    public OpenMeteoMarineClient(RestClient restClient, String baseUrl, Duration timeout, Clock clock) {
        this.baseUrl = Objects.requireNonNull(baseUrl, "baseUrl must not be null");
        this.call = new ExternalCall(restClient, SOURCE, timeout, clock);
    }

    @Override
    public FetchResult<MarineSeries> fetch(Coordinates location, LocalDate startDate, LocalDate endDate) {
        String latitude = OpenMeteoWeatherClient.plain(location.latitude());
        String longitude = OpenMeteoWeatherClient.plain(location.longitude());
        URI uri = UriComponentsBuilder.fromUriString(baseUrl)
                .pathSegment("v1", "marine")
                .queryParam("latitude", latitude)
                .queryParam("longitude", longitude)
                .queryParam("hourly", HOURLY_VARIABLES)
                .queryParam("timezone", "Asia/Tokyo")
                .queryParam("start_date", startDate)
                .queryParam("end_date", endDate)
                .encode()
                .build()
                .toUri();
        String target =
                "latitude=" + latitude + " longitude=" + longitude + " startDate=" + startDate + " endDate=" + endDate;
        return call.get(
                uri,
                MarineForecast.class,
                OpenMeteoMarineClient::toSeries,
                series -> series.hours().size(),
                target);
    }

    /** 応答をドメインの系列に変える。格子点の座標や必須の項目がない、配列の長さが合わない、時刻が読めないときは形式の誤り。 */
    static MarineSeries toSeries(MarineForecast response) {
        Coordinates gridPoint = gridPoint(response);
        MarineHourly hourly = OpenMeteoParsing.required(response.hourly(), "hourly");
        List<@Nullable String> times = OpenMeteoParsing.required(hourly.time(), "hourly.time");
        int size = times.size();
        List<@Nullable Double> waveHeight = OpenMeteoParsing.sameLength(hourly.waveHeight(), "wave_height", size);
        List<@Nullable Double> waveDirection =
                OpenMeteoParsing.sameLength(hourly.waveDirection(), "wave_direction", size);
        List<@Nullable Double> wavePeriod = OpenMeteoParsing.sameLength(hourly.wavePeriod(), "wave_period", size);
        List<@Nullable Double> swellHeight =
                OpenMeteoParsing.sameLength(hourly.swellWaveHeight(), "swell_wave_height", size);
        List<@Nullable Double> swellDirection =
                OpenMeteoParsing.sameLength(hourly.swellWaveDirection(), "swell_wave_direction", size);
        List<@Nullable Double> swellPeriod =
                OpenMeteoParsing.sameLength(hourly.swellWavePeriod(), "swell_wave_period", size);
        List<@Nullable Double> seaLevel =
                OpenMeteoParsing.sameLength(hourly.seaLevelHeightMsl(), "sea_level_height_msl", size);

        List<MarineSeries.Hour> hours = new ArrayList<>(size);
        for (int i = 0; i < size; i++) {
            hours.add(new MarineSeries.Hour(
                    OpenMeteoParsing.time(times.get(i), i),
                    waveHeight.get(i),
                    waveDirection.get(i),
                    wavePeriod.get(i),
                    swellHeight.get(i),
                    swellDirection.get(i),
                    swellPeriod.get(i),
                    seaLevel.get(i)));
        }
        try {
            return new MarineSeries(gridPoint, hours);
        } catch (IllegalArgumentException e) {
            throw new MalformedResponseException("hourly.time is not in strictly ascending order", e);
        }
    }

    /** 応答の最上位の {@code latitude}・{@code longitude}（値を返した格子点、要件 3.2）。 */
    private static Coordinates gridPoint(MarineForecast response) {
        double latitude = OpenMeteoParsing.required(response.latitude(), "latitude");
        double longitude = OpenMeteoParsing.required(response.longitude(), "longitude");
        try {
            return new Coordinates(latitude, longitude);
        } catch (IllegalArgumentException e) {
            throw new MalformedResponseException(
                    "grid point is out of range: latitude=" + latitude + " longitude=" + longitude, e);
        }
    }
}
