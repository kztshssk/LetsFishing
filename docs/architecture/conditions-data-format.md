# 条件データの形式

`conditions` モジュールが返す条件データ（`MarineConditions`）の読み方。形式の正本は `.kiro/specs/marine-conditions/design.md`（「conditions の公開 API」）、調べた根拠は `.kiro/specs/marine-conditions/research.md` にある。

## 潮回り

日ごとの値（`DailyConditions`）の `moonAgeDays`（月齢）と `tidePhase`（潮回り）の決め方。

### 月齢

- その日の正午（Asia/Tokyo）の時点で、直前の朔（新月）から経過した日数（小数）
- 朔の時刻は commons-suncalc の月の位相の計算で求める。外部ソースを使わないので、取得の成否にかかわらず値が入る
- 朔の時刻が正午より後の日は、ひとつ前の朔から数えるので 29 台になる。翌日の正午には 0〜1 になる

### 月齢と潮回りの対応表

月齢を整数に切り捨て、次の表で潮回りを引く。29 以上は大潮とする（朔望月は最長で約 29.8 日）。

| 月齢（切り捨て） | 潮回り |
|---|---|
| 0, 1, 2 | 大潮 |
| 3, 4, 5, 6 | 中潮 |
| 7, 8, 9 | 小潮 |
| 10 | 長潮 |
| 11 | 若潮 |
| 12, 13 | 中潮 |
| 14, 15, 16, 17 | 大潮 |
| 18, 19, 20, 21 | 中潮 |
| 22, 23, 24 | 小潮 |
| 25 | 長潮 |
| 26 | 若潮 |
| 27, 28 | 中潮 |
| 29 | 大潮 |

- 気象庁や国立天文台は、潮回りの名前と月齢の公式な対応表を定めていない。この表は日本の潮見表で一般に使われる対応を採った（[国立天文台 暦Wiki「大潮・小潮」](https://eco.mtk.nao.ac.jp/koyomi/wiki/C4ACBCAE2FC2E7C4ACBEAEC4AC.html)）
- 潮回りの英語の定数は `TidePhase` の `OOSHIO`（大潮）、`NAKASHIO`（中潮）、`KOSHIO`（小潮）、`NAGASHIO`（長潮）、`WAKASHIO`（若潮）
- 表の正本はコードの `TidePhaseTable`（`conditions/domain/`）。この節の表と一致することを単体テスト（`TidePhaseTableTest`）が文書を読んで確かめるので、表を変えるときはコードと文書を同じ変更で直す。spot-comparison の採点も見直す
