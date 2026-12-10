"""条件データ機能の FastAPI 依存。

他領域（spot-comparison など）は ``Depends(get_conditions_service)`` でサービスを得る。
テストでは ``app.dependency_overrides[get_conditions_service]`` で差し替えられる（要件 10.4）。
"""

from fastapi import Request

from app.conditions.service import ConditionsService


def get_conditions_service(request: Request) -> ConditionsService:
    """起動フックが ``app.state.conditions_service`` に置いたサービスを返す。"""
    service: ConditionsService = request.app.state.conditions_service
    return service
