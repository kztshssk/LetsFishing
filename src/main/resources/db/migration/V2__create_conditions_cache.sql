-- 気象・海洋予報のキャッシュ。作り直せるデータなので失ってよい（deployment.md）
-- 座標は 0.01 度に丸めたキー。日本周辺の範囲は業務ルールなので CHECK には入れない
CREATE TABLE forecast_cache (
    kind             varchar(10)  NOT NULL,
    lat_key          numeric(5,2) NOT NULL,
    lon_key          numeric(5,2) NOT NULL,
    window_start     date,
    fetched_at       timestamptz,
    payload          text,
    last_failed_at   timestamptz,
    retry_not_before timestamptz,
    CONSTRAINT forecast_cache_pkey PRIMARY KEY (kind, lat_key, lon_key),
    CONSTRAINT forecast_cache_kind_check CHECK (kind IN ('WEATHER', 'MARINE'))
);

-- 気象庁の潮位表のキャッシュ（地点・年ごとのテキスト、掲載なし、失敗の記録）。作り直せるデータなので失ってよい
-- 指定された地点コードはマスタになくても取りにいくので、tide_station への外部キーは張らない
CREATE TABLE tide_table_cache (
    station_code varchar(2)  NOT NULL,
    year         smallint    NOT NULL,
    status       varchar(15) NOT NULL,
    checked_at   timestamptz NOT NULL,
    content      text,
    CONSTRAINT tide_table_cache_pkey PRIMARY KEY (station_code, year),
    CONSTRAINT tide_table_cache_status_check CHECK (status IN ('FOUND', 'NOT_PUBLISHED', 'FAILED'))
);
