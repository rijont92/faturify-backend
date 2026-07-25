from fastapi import APIRouter

from app.core.deps import CurrentBusiness, CurrentUser, DbSession
from app.schemas.auth import (
    AuthSessionOut,
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthSessionOut)
def register(payload: RegisterRequest, db: DbSession) -> AuthSessionOut:
    return auth_service.register_user(db, payload)


@router.post("/login", response_model=AuthSessionOut)
def login(payload: LoginRequest, db: DbSession) -> AuthSessionOut:
    return auth_service.login_user(db, payload)


@router.get("/me", response_model=AuthSessionOut)
def me(
    db: DbSession,
    user: CurrentUser,
    business: CurrentBusiness,
) -> AuthSessionOut:
    return auth_service.build_me_session(user, business)


@router.post("/logout", response_model=LogoutResponse)
def logout(user: CurrentUser) -> LogoutResponse:
    _ = user
    return LogoutResponse(ok=True)
