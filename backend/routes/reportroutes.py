from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

try:
    from ..services.reportservices import (
        business_report,
        dashboard_summary,
        list_transactions,
    )
    from ..services.users import get_id
except ImportError:
    from services.reportservices import (
        business_report,
        dashboard_summary,
        list_transactions,
    )
    from services.users import get_id


router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/dashboard")
def get_dashboard(user_id: int = Depends(get_id)) -> dict[str, Any]:
    return dashboard_summary(user_id)


@router.get("/reports")
def get_report(
    start_date: str | None = None,
    end_date: str | None = None,
    grouping: str = Query(default="day", pattern="^(day|week|month)$"),
    user_id: int = Depends(get_id),
) -> dict[str, Any]:
    try:
        return business_report(
            user_id,
            start_date=start_date,
            end_date=end_date,
            grouping=grouping,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/transactions")
def get_transactions(
    kind: str = Query(default="all", pattern="^(all|sales|purchases)$"),
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=500, ge=1, le=10_000),
    user_id: int = Depends(get_id),
) -> list[dict[str, Any]]:
    try:
        return list_transactions(
            user_id,
            kind=kind,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
