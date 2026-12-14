# 潮位観測地点マスタの作り方と年版の更新

`tide_station` 表（観測地点マスタ）の元データ、最初の内容の作り方、翌年の版への更新の手順。表の定義と使い方の正本は `.kiro/specs/marine-conditions/design.md`（「データモデル」「永続化アダプタ」）と、研究の記録 `.kiro/specs/marine-conditions/research.md`（「気象庁の潮位表」）。

## 元データ

| 項目 | 内容 |
|---|---|
| 出典 | 気象庁「潮位表掲載地点一覧表（2026年）」 <https://www.data.jma.go.jp/kaiyou/db/tide/suisan/station.php> |
| 利用条件 | 政府標準利用規約 2.0（出典を示せば利用できる） |
| 使う列 | 地点記号、掲載地点名、緯度（北緯）、経度（東経）。番号は並び順にだけ使い、表には入れない |
| 地点数 | 2026 年版は 239 地点（番号 1〜239） |
| 最初の内容 | `src/main/resources/db/migration/V3__create_tide_station.sql`（2026-12-15 に一覧表を取得して作成） |

- 一覧表は年ごとの版があり、地点は年によって増減する。一覧表にない年の潮位表のテキストは 404 になり、アプリは潮汐を代替（`NOT_PUBLISHED`）にする
- 緯度・経度は一覧表の表記（`45゜24'` のような度と分）をそのまま整数で写す。度への換算は conditions の永続化アダプタが行う（手作業の換算の誤りを避けるため）
- 元にした年版を `source_year` に持つ

## 表の列

| 列 | 内容 | 一覧表の列 |
|---|---|---|
| `code` | 地点記号（英大文字と数字の 2 文字、主キー） | 地点記号 |
| `name` | 地点名（50 文字まで） | 掲載地点名（括弧も一覧表どおり。例: `八丈島（八重根）`） |
| `latitude_deg`、`latitude_min` | 緯度の度（0〜90）と分（0〜59） | 緯度（北緯） |
| `longitude_deg`、`longitude_min` | 経度の度（0〜180）と分（0〜59） | 経度（東経） |
| `source_year` | 元にした一覧表の年版 | ページの見出しの年 |

アプリ（`TideStationAdapter`）は要求のたびに表を読むので、表の更新はアプリの再起動なしで反映される。

## 一覧表から INSERT 文を作る手順

1. 一覧表のページを開き、見出しが対象の年（例: 「潮位表掲載地点一覧表（2026年）」）であることを確かめる。2026-12-15 の時点では、上の URL が 2026 年版を表示する
2. ページの HTML を UTF-8 で保存する（例: `station2026.html`）。保存したファイルはリポジトリに入れない
3. 下のスクリプトで、表の各行から番号・地点記号・地点名・度と分を取り出し、INSERT 文の値の行にする。度分の表記（`度゜分'`）に合わない行があれば止まる

   ```python
   # 使い方: python -I make_tide_station_rows.py station2026.html 2026 > rows.sql
   import html, re, sys

   source, year = sys.argv[1], int(sys.argv[2])
   page = open(source, encoding="utf-8").read()
   rows = re.findall(
       r'<tr\s+class="mtx"><td>(\d+)</td>\s*<td>([^<]*)</td><td>(.*?)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>',
       page, re.S)
   values = []
   for number, code, name, lat, lon in rows:
       name = html.unescape(re.sub(r"<[^>]+>", "", name)).strip()
       lat_m = re.fullmatch(r"\s*(\d+)゜(\d+)'\s*", lat)
       lon_m = re.fullmatch(r"\s*(\d+)゜(\d+)'\s*", lon)
       if not (re.fullmatch(r"[A-Z0-9]{2}", code.strip()) and lat_m and lon_m and "'" not in name):
           sys.exit(f"一覧表の {number} 番の行を読めない: {code} {name} {lat} {lon}")
       degrees = [int(lat_m[1]), int(lat_m[2]), int(lon_m[1]), int(lon_m[2])]  # 一覧表の 0 埋め（01）を外す
       values.append(f"    ('{code.strip()}', '{name}', {', '.join(map(str, degrees))}, {year})")
   numbers = [int(r[0]) for r in rows]
   if numbers != list(range(1, len(rows) + 1)):
       sys.exit("番号が 1 から連続していない。表の読み取りを確かめる")
   if len({r[1] for r in rows}) != len(rows):
       sys.exit("地点記号が重複している")
   sys.stdout.reconfigure(encoding="utf-8")
   print(f"-- {len(values)} 地点")
   print(",\n".join(values) + ";")
   ```

4. 出力の地点数が一覧表の最後の番号と一致することを確かめ、数件（北端の稚内 `WN`、南端・西端の与那国 `YJ`、東端の南鳥島 `MC` など）を一覧表と目で照合する
5. 値の行を、次の INSERT 文の後ろにつなぐ

   ```sql
   INSERT INTO tide_station (code, name, latitude_deg, latitude_min, longitude_deg, longitude_min, source_year) VALUES
       ('WN', '稚内', 45, 24, 141, 41, 2026),
       ('KE', '枝幸', 44, 56, 142, 35, 2026),
       -- ……一覧表の番号の順にすべての地点……
       ('FK', '深浦', 40, 39, 139, 56, 2026);
   ```

## 翌年の版への更新

更新は新しい Flyway のマイグレーションとして入れる。適用済みの `V3__create_tide_station.sql` は書き換えない（Flyway のチェックサムが合わなくなり、起動に失敗する。[ADR-0016](../adr/0016-flyway-backward-compatible-migration.md)）。マイグレーションはアプリの起動時に、本番を含むすべての環境に同じ内容で適用される。

1. 新しい年の一覧表が公開されたら、上の手順で新しい年の値の行を作る
2. 今の表との違い（追加・削除・名称や座標の変更）を確かめる。違いの一覧はプルリクエストの説明に書く
3. `src/main/resources/db/migration/V{次の番号}__update_tide_station_{年}.sql` を作る（例: `V7__update_tide_station_2027.sql`）
4. `./gradlew test` で、マイグレーションが通ること、件数が新しい一覧表の地点数と一致することを確かめる。観測地点の件数の期待値（`ConditionsMigrationTest` の地点数）も新しい版に合わせて直す

### 例 1: 全地点を新しい版で置き換える（基本の方法）

PostgreSQL では、Flyway は 1 つのマイグレーションを 1 つのトランザクションで実行する。削除と追加の途中の状態はほかの要求から見えない。

```sql
-- 気象庁「潮位表掲載地点一覧表（2027年）」で観測地点マスタを置き換える
DELETE FROM tide_station;

INSERT INTO tide_station (code, name, latitude_deg, latitude_min, longitude_deg, longitude_min, source_year) VALUES
    ('WN', '稚内', 45, 24, 141, 41, 2027),
    -- ……新しい一覧表のすべての地点……
    ('FK', '深浦', 40, 39, 139, 56, 2027);
```

### 例 2: 違いだけを直す

違いが少なく、差分を読みやすくしたいときに使う。変わらない地点も `source_year` を新しい年にする。

```sql
-- 追加された地点
INSERT INTO tide_station (code, name, latitude_deg, latitude_min, longitude_deg, longitude_min, source_year)
VALUES ('XX', '新しい地点', 35, 0, 139, 0, 2027);

-- 一覧表からなくなった地点
DELETE FROM tide_station WHERE code IN ('YY');

-- 名称や座標が変わった地点
UPDATE tide_station
SET name = '変更後の名称', latitude_deg = 35, latitude_min = 1, longitude_deg = 139, longitude_min = 2
WHERE code = 'ZZ';

-- 残った地点を新しい版にそろえる
UPDATE tide_station SET source_year = 2027;
```

`XX`・`YY`・`ZZ` と名称・座標は書き方の例で、実在の地点ではない。実際の値は一覧表から写す。

### 更新後の確認

```sql
-- 件数と年版（新しい一覧表の地点数、年は 1 つだけ）
SELECT source_year, count(*) FROM tide_station GROUP BY source_year;

-- 地点記号の形式（0 件であること）
SELECT code FROM tide_station WHERE code !~ '^[A-Z0-9]{2}$';

-- 釣り場が指定している地点記号のうち、マスタからなくなったもの
SELECT name, tide_station_code FROM spot
WHERE tide_station_code IS NOT NULL
  AND tide_station_code NOT IN (SELECT code FROM tide_station);
```

- 最後の確認で出た釣り場は、指定の地点の潮位表が取れなくなっている可能性がある（指定の地点はマスタになくても取りにいき、掲載がなければ潮汐は代替になる）。釣り場の編集画面で地点記号を直す
- 潮位表のキャッシュ（`tide_table_cache`）は消さなくてよい。地点・年ごとの記録なので、新しい年の潮位表は新しく取得される
