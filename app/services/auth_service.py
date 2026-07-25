from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import generate_id, utcnow
from app.core.security import create_access_token, hash_password, verify_password
from app.models.business import Business
from app.models.user import User
from app.schemas.auth import AuthSessionOut, LoginRequest, RegisterRequest, UserOut
from app.schemas.business import BusinessOut


def _to_session(user: User, business: Business, token: str, expires_at: datetime) -> AuthSessionOut:
    return AuthSessionOut(
        user=UserOut(
            id=user.id,
            name=user.name,
            email=user.email,
            business_id=user.business_id,
        ),
        business=BusinessOut(
            id=business.id,
            name=business.name,
            owner=business.owner,
            email=business.email,
            phone=business.phone,
            category=business.category,  # type: ignore[arg-type]
            created_at=business.created_at,
        ),
        token=token,
        expires_at=expires_at,
    )


def register_user(db: Session, payload: RegisterRequest) -> AuthSessionOut:
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists",
        )

    business_id = generate_id("biz")
    user_id = generate_id("usr")
    now = utcnow()

    business = Business(
        id=business_id,
        name=payload.business_name,
        owner=payload.owner_name,
        email=payload.email.lower(),
        phone=payload.phone or None,
        category=payload.category,
        created_at=now,
    )
    user = User(
        id=user_id,
        name=payload.owner_name,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        business_id=business_id,
        created_at=now,
    )
    db.add(business)
    db.add(user)
    db.commit()
    db.refresh(business)
    db.refresh(user)

    token, expires_at = create_access_token(
        subject=user.id,
        business_id=business.id,
        email=user.email,
    )
    return _to_session(user, business, token, expires_at)


def login_user(db: Session, payload: LoginRequest) -> AuthSessionOut:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    business = db.get(Business, user.business_id)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business profile not found",
        )

    settings = get_settings()
    if payload.remember_me:
        expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    else:
        expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    token, expires_at = create_access_token(
        subject=user.id,
        business_id=business.id,
        email=user.email,
        expires_delta=expires_delta,
    )
    return _to_session(user, business, token, expires_at)


def build_me_session(user: User, business: Business, token: str | None = None) -> AuthSessionOut:
    settings = get_settings()
    if token:
        access_token = token
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )
    else:
        access_token, expires_at = create_access_token(
            subject=user.id,
            business_id=business.id,
            email=user.email,
        )
    return _to_session(user, business, access_token, expires_at)
