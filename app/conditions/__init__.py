"""外部条件データ（marine-conditions）。

指定座標・期間の風・天気・波・潮汐・日の出入り・潮回りを、単位と出典付きの DTO で返す。
他領域が使ってよい入口は ``models`` / ``service`` / ``dependencies`` だけで、``feature`` は
``app/main.py`` だけがインポートする。``app.spots`` / ``app.comparison`` はインポートしない。
"""
