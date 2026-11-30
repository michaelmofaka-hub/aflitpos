from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

try:
    from ..realtime import emit_user_event
    from ..services.purchaseservices import create_purchase, list_purchases
    from ..services.users import get_id
except ImportError:
    from realtime import emit_user_event
    from services.purchaseservices import create_purchase, list_purchases
    from services.users import get_id


router = APIRouter(prefix="/api/purchases", tags=["purchases"])


class PurchaseRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=100)
    stock_id: int = Field(gt=0)
    supplier: str = Field(default="", max_length=160)
    quantity: float = Field(gt=0)
    unit_cost: float = Field(ge=0)


@router.get("")
def get_purchases(
    limit: int = Query(default=500, ge=1, le=10_000),
    user_id: int = Depends(get_id),
) -> list[dict[str, Any]]:
    return list_purchases(user_id, limit)


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_purchase(
    request: PurchaseRequest,
    user_id: int = Depends(get_id),
) -> dict[str, Any]:
    try:
        purchase = create_purchase(
            user_id=user_id,
            client_id=request.client_id,
            stock_id=request.stock_id,
            supplier=request.supplier,
            quantity=request.quantity,
            unit_cost=request.unit_cost,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await emit_user_event(user_id, "purchases", "created", purchase)
    return purchase
