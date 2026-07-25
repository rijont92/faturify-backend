from datetime import datetime
from typing import Literal, Optional

from pydantic import EmailStr, Field

from app.schemas.business import BusinessOut
from app.schemas.common import CamelModel


class UserOut(CamelModel):
    id: str
    name: str
    email: EmailStr
    business_id: str


class AuthSessionOut(CamelModel):
    user: UserOut
    business: BusinessOut
    token: str
    expires_at: datetime


class RegisterRequest(CamelModel):
    business_name: str = Field(min_length=1)
    owner_name: str = Field(min_length=1)
    email: EmailStr
    phone: str = ""
    password: str = Field(min_length=6)
    category: Literal[
        "Construction Materials / Building Supply",
        "Pharmacy",
        "Grocery Store / Market",
        "Supermarket",
        "Restaurant & Food Service",
        "Electronics Store",
        "Clothing Store",
        "Warehouse / Distribution",
        "Agriculture & Farming",
        "Automotive Parts",
        "Beauty & Cosmetics",
        "Other",
    ]


class LoginRequest(CamelModel):
    email: EmailStr
    password: str
    remember_me: bool = False


class LogoutResponse(CamelModel):
    ok: bool = True


class MeResponse(CamelModel):
    user: UserOut
    business: BusinessOut
    token: Optional[str] = None
    expires_at: Optional[datetime] = None
