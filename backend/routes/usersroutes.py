from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

try:
    from ..services.users import create_user, login_user, revoke_session
except ImportError:
    from services.users import create_user, login_user, revoke_session

router = APIRouter(prefix="/users", tags=["users"])


class CreateUserRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    email: str = Field(min_length=3, max_length=255)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


@router.post("/add/", status_code=status.HTTP_201_CREATED)
def create_users_endpoint(request: CreateUserRequest):
    try:
        return create_user(
            name=request.name,
            password=request.password,
            email=request.email,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

@router.post("/login/", status_code=status.HTTP_200_OK)
def login_endpoint(request: LoginRequest):
    try:
        return login_user(
            email=request.email,
            password=request.password,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


@router.post("/logout/")
def logout_endpoint(authorization: str | None = Header(default=None)) -> dict[str, str]:
    revoke_session(authorization)
    return {"message": "Logged out"}