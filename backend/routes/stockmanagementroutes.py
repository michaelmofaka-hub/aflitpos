from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from ..realtime import emit_user_event
    from ..services.stockmanagementservices import delete_stock, update_stock
    from ..services.users import get_id
except ImportError:
    from realtime import emit_user_event
    from services.stockmanagementservices import delete_stock, update_stock
    from services.users import get_id


router = APIRouter(prefix="/api/stocks", tags=["stock"])


class StockUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    value: float = Field(ge=0)
    price: float = Field(ge=0)


@router.put("/{stock_id}")
async def edit_stock(
    stock_id: int,
    request: StockUpdate,
    user_id: int = Depends(get_id),
) -> dict[str, int | str | float]:
    try:
        stock = update_stock(
            user_id=user_id,
            stock_id=stock_id,
            name=request.name,
            value=request.value,
            price=request.price,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await emit_user_event(user_id, "stocks", "updated", stock)
    return stock


@router.delete("/{stock_id}")
async def remove_stock(
    stock_id: int,
    user_id: int = Depends(get_id),
) -> dict[str, str]:
    try:
        delete_stock(user_id=user_id, stock_id=stock_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await emit_user_event(
        user_id,
        "stocks",
        "deleted",
        {"stock_id": stock_id},
    )
    return {"message": "Stock item deleted."}
