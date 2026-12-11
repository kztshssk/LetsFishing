"""ConditionsFetcher: 複数釣り場の条件データを並行数の上限付きで要求する（7.4, 11.2, 11.3）。

- 注入された ``ConditionsProvider``（``ConditionsService`` が構造的に満たす）経由の非同期呼び出し
  だけを行い、HTTP・DB には直接触れない
- 1 釣り場につき 1 回だけ、期間は常に ``today``〜``today + 3 日``（conditions のキャッシュに命中
  させるため、表示する日付によらず同じ窓）。リトライしない
- 同時に ``get_conditions`` を実行する釣り場の数を ``asyncio.Semaphore`` で
  ``max_concurrent`` 以下に抑える。結果は入力の釣り場の順序を保つ
- ``ConditionsQueryError``（午前 0 時またぎの ``date_out_of_range`` を含む）と想定外の例外は、
  その釣り場だけの失敗（``FETCH_FAILED_MESSAGE``）に変換する。想定外の例外はロガー
  ``app.comparison`` に WARNING（スタックトレース付き）で記録する
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Protocol

from app.conditions.models import ConditionsQueryError, MarineConditions
from app.spots.models import SpotDTO

logger = logging.getLogger("app.comparison")

# 要求期間: 今日〜今日から 3 日後
WINDOW_DAYS_AHEAD: Final[int] = 3

FETCH_FAILED_MESSAGE: Final[str] = (
    "条件データを取得できませんでした。時間をおいて再読み込みしてください"
)


class ConditionsProvider(Protocol):
    """``ConditionsService.get_conditions`` と同じ形の条件データの提供元。"""

    async def get_conditions(
        self,
        *,
        lat: float,
        lon: float,
        start_date: date,
        end_date: date,
        tide_station_code: str | None = None,
    ) -> MarineConditions: ...


@dataclass(frozen=True)
class SpotFetchResult:
    """1 釣り場の取得結果。``conditions`` が None のとき ``error_message`` は必ず設定される。"""

    spot: SpotDTO
    conditions: MarineConditions | None
    error_message: str | None


async def fetch_conditions_for_spots(
    provider: ConditionsProvider,
    spots: Sequence[SpotDTO],
    today: date,
    max_concurrent: int,
) -> list[SpotFetchResult]:
    """各釣り場の条件データを並行数の上限付きで 1 回ずつ要求し、入力順の結果を返す。"""
    if max_concurrent < 1:
        raise ValueError("max_concurrent must be >= 1")
    if not spots:
        return []
    semaphore = asyncio.Semaphore(max_concurrent)
    end_date = today + timedelta(days=WINDOW_DAYS_AHEAD)

    async def fetch_one(spot: SpotDTO) -> SpotFetchResult:
        async with semaphore:
            try:
                conditions = await provider.get_conditions(
                    lat=spot.lat,
                    lon=spot.lon,
                    start_date=today,
                    end_date=end_date,
                    tide_station_code=spot.tide_station_override,
                )
            except ConditionsQueryError:
                return SpotFetchResult(
                    spot=spot, conditions=None, error_message=FETCH_FAILED_MESSAGE
                )
            except Exception:
                logger.warning(
                    "conditions fetch failed unexpectedly for spot id=%s", spot.id, exc_info=True
                )
                return SpotFetchResult(
                    spot=spot, conditions=None, error_message=FETCH_FAILED_MESSAGE
                )
        return SpotFetchResult(spot=spot, conditions=conditions, error_message=None)

    return list(await asyncio.gather(*(fetch_one(spot) for spot in spots)))
