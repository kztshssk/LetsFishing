package com.letsfishing.conditions.domain;

import com.letsfishing.conditions.Attribution;
import java.net.URI;
import java.util.List;

/**
 * 本機能が使うソースの出典（要件 9.2、9.3）。表示文とリンクはこのクラスだけが持つ。
 *
 * <p>出典を変えるときは、spot-comparison と spot-registry の共通フッターの文言を確かめ直す（design.md「再検証が必要になる変更」）。
 */
public final class SourceAttributions {

    /** Open-Meteo の気象予報と海洋予報（CC BY 4.0）。 */
    public static final Attribution OPEN_METEO = new Attribution(
            "Open-Meteo", "Weather data by Open-Meteo.com", URI.create("https://open-meteo.com/"), "CC BY 4.0");

    /** 気象庁の潮位表（政府標準利用規約 2.0）。 */
    public static final Attribution JMA_TIDE_TABLE = new Attribution(
            "気象庁",
            "出典：気象庁ホームページ（潮位表）を加工して作成",
            URI.create("https://www.data.jma.go.jp/kaiyou/db/tide/suisan/index.php"),
            "政府標準利用規約 2.0");

    /** 本機能が使い得るすべてのソースの出典（要件 9.4）。 */
    public static final List<Attribution> ALL = List.of(OPEN_METEO, JMA_TIDE_TABLE);

    private SourceAttributions() {}
}
