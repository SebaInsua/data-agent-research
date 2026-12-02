from fastapi import APIRouter, Request, status

from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    UserResponse,
    TokenResponse
)
from app.services.auth_service import register_user, authenticate_user


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register(data: RegisterRequest, request: Request):
    return register_user(
        db_pool=request.app.state.db_pool,
        email=str(data.email),
        password=data.password
    )


@router.post(
    "/login",
    response_model=TokenResponse
)
def login(data: LoginRequest, request: Request):
    return authenticate_user(
        db_pool=request.app.state.db_pool,
        email=str(data.email),
        password=data.password
    )