-- 釣り場。日本周辺の範囲は業務ルールなので CHECK には入れず、ドメインと入力の検証で守る
CREATE TABLE spot (
    id                  uuid             NOT NULL,
    name                varchar(50)      NOT NULL,
    latitude            double precision NOT NULL,
    longitude           double precision NOT NULL,
    spot_type           varchar(20)      NOT NULL,
    seaward_bearing_deg smallint         NOT NULL,
    memo                varchar(1000),
    comparison_target   boolean          NOT NULL DEFAULT true,
    tide_station_code   varchar(2),
    CONSTRAINT spot_pkey PRIMARY KEY (id),
    CONSTRAINT spot_name_key UNIQUE (name),
    CONSTRAINT spot_latitude_check CHECK (latitude BETWEEN -90 AND 90),
    CONSTRAINT spot_longitude_check CHECK (longitude BETWEEN -180 AND 180),
    CONSTRAINT spot_spot_type_check CHECK (spot_type IN ('BREAKWATER', 'ROCKY', 'SURF')),
    CONSTRAINT spot_seaward_bearing_deg_check CHECK (seaward_bearing_deg BETWEEN 0 AND 359)
);
