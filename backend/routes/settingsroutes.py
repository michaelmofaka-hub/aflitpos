from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from ..realtime import emit_user_event
    from ..services.settingsservices import get_settings, save_settings
    from ..services.users import get_id
except ImportError:
    from realtime import emit_user_event
    from services.settingsservices import get_settings, save_settings
    from services.users import get_id


router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsRequest(BaseModel):
    shop_name: str = Field(min_length=1, max_length=100)
    location: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=254)
    report_group: str = Field(default="day", pattern="^(day|week|month)$")


@router.get("")
def read_settings(user_id: int = Depends(get_id)) -> dict[str, str]:
    return get_settings(user_id)


@router.put("")
async def update_settings(
    request: SettingsRequest,
    user_id: int = Depends(get_id),
) -> dict[str, str]:
    try:
        settings = save_settings(
            user_id=user_id,
            shop_name=request.shop_name,
            location=request.location,
            phone=request.phone,
            email=str(request.email or ""),
            report_group=request.report_group,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    await emit_user_event(user_id, "settings", "updated", settings)
    return settings
