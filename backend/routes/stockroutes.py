from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

try:
    from ..realtime import emit_user_event
    from ..services.stockservices import create_stock, list_stock
    from ..services.users import get_id
except ImportError:
    from realtime import emit_user_event
    from services.stockservices import create_stock, list_stock
    from services.users import get_id


router = APIRouter(prefix="/api/stocks", tags=["stock"])


class StockItem(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    value: float
    price: float
    client_id: str | None = Field(default=None, max_length=100)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_stock_endpoint(
    item: StockItem,
    user_id: int = Depends(get_id),
) -> dict[str, int | str | float]:
    try:
        stock = create_stock(
            name=item.name,
            value=item.value,
            price=item.price,
            user_id=user_id,
            client_id=item.client_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    await emit_user_event(user_id, "stocks", "created", stock)
    return stock


@router.get("")
def get_stock_endpoint(
    user_id: int = Depends(get_id),
) -> list[dict[str, int | str | float]]:
    return list_stock(user_id)
