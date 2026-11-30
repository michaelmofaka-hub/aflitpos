from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

try:
    from ..realtime import emit_user_event
    from ..services.salesservices import create_cash_sale, list_sales
    from ..services.users import get_id
except ImportError:
    from realtime import emit_user_event
    from services.salesservices import create_cash_sale, list_sales
    from services.users import get_id


router = APIRouter(prefix="/api/sales", tags=["sales"])


class SaleLine(BaseModel):
    stock_id: int = Field(gt=0)
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)


class CashSaleRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=100)
    items: list[SaleLine] = Field(min_length=1, max_length=100)
    amount_paid: float = Field(ge=0)


@router.get("")
def get_sales(
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=500, ge=1, le=10_000),
    user_id: int = Depends(get_id),
) -> list[dict[str, Any]]:
    try:
        return list_sales(
            user_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_sale(
    request: CashSaleRequest,
    user_id: int = Depends(get_id),
) -> dict[str, Any]:
    try:
        sale = create_cash_sale(
            user_id=user_id,
            client_id=request.client_id,
            items=[item.model_dump() for item in request.items],
            amount_paid=request.amount_paid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await emit_user_event(user_id, "sales", "created", sale)
    return sale
