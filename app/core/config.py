"""アプリ共通の設定（環境変数 ``LETSFISHING_*`` で上書きできる）。

環境変数接頭辞の規約:
- core の共通設定は ``LETSFISHING_`` を使う（例: ``LETSFISHING_DATABASE_URL``）
- 機能固有の設定は各機能が自分の設定クラスで ``LETSFISHING_<FEATURE>_`` を使う。
  本クラスに機能固有の項目を追加しない
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全機能が共有する設定。"""

    model_config = SettingsConfigDict(env_prefix="LETSFISHING_", extra="ignore")

    app_name: str = "LetsFishing"
    database_url: str = "sqlite:///./data/letsfishing.db"
