# 外部ソースの実データの見本

テストがネットワークに出ずに使うための、外部ソースの実際の取得結果（要件 10.4）。値は手で書き換えていない。形の調べた結果は `.kiro/specs/marine-conditions/research.md` の「実装時に確かめること」にある。

- 取得日時: 2026-12-15 07:54（Asia/Tokyo）= 2026-12-14T22:54Z
- 地点: 布良（気象庁の地点記号 `MR`、北緯 34°55′・東経 139°50′）。Open-Meteo には、この座標を 0.01 度に丸めた `34.92, 139.83` を渡した
- 期間: 取得日の今日〜3 日後（2026-12-15〜2026-12-18）

| ファイル | 問い合わせ | 内容 |
|---|---|---|
| `open-meteo-forecast.json` | `https://api.open-meteo.com/v1/forecast?latitude=34.92&longitude=139.83&hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation,weather_code&wind_speed_unit=ms&timezone=Asia/Tokyo&start_date=2026-12-15&end_date=2026-12-18` | 応答の本文そのまま（UTF-8、末尾の改行なし） |
| `open-meteo-marine.json` | `https://marine-api.open-meteo.com/v1/marine?latitude=34.92&longitude=139.83&hourly=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,swell_wave_period,sea_level_height_msl&timezone=Asia/Tokyo&start_date=2026-12-15&end_date=2026-12-18` | 応答の本文そのまま（UTF-8、末尾の改行なし） |
| `jma-tide-MR-2026.txt` | `https://www.data.jma.go.jp/kaiyou/data/db/tide/suisan/txt/2026/MR.txt` | 全 365 行のうち 347〜353 行目（2026-12-13〜2026-12-19）を、バイトのまま切り出した。ASCII、改行は LF |

潮位表の見本の 7 日はすべて満潮・干潮の 3〜4 組目が空き枠（時刻 `9999`、潮位 `999`）で、2026-12-19 は満潮が 1 回だけ（2〜4 組目が空き枠）。
