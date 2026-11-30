from typing import Any

import socketio
from fastapi import HTTPException

try:
    from .services.users import get_id
except ImportError:
    from services.users import get_id


sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
)


@sio.event
async def connect(sid: str, _environ: dict[str, Any], auth: Any = None) -> bool:
    if not isinstance(_environ, dict):
        return False
    token = auth.get("token") if isinstance(auth, dict) else None
    if not isinstance(token, str) or not token.strip():
        return False

    try:
        user_id = get_id(f"Bearer {token}")
    except HTTPException:
        return False

    await sio.save_session(sid, {"user_id": user_id})
    await sio.enter_room(sid, f"user:{user_id}")
    return True


async def emit_user_event(
    user_id: int,
    resource: str,
    action: str,
    data: dict[str, Any],
) -> None:
    await sio.emit(
        "data:update",
        {"resource": resource, "action": action, "data": data},
        room=f"user:{user_id}",
    )
