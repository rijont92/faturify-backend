from datetime import datetime
from typing import Literal, Optional

from pydantic import EmailStr

from app.schemas.common import CamelModel

BusinessCategory = Literal[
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


class BusinessOut(CamelModel):
    id: str
    name: str
    owner: str
    email: EmailStr
    phone: Optional[str] = None
    category: BusinessCategory
    created_at: datetime
