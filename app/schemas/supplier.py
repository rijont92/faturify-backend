from typing import Optional

from app.schemas.common import CamelModel


class SupplierOut(CamelModel):
    id: str
    name: str
    contact: str
    email: Optional[str] = None
    phone: Optional[str] = None
    category: Optional[str] = None
    total_orders: Optional[int] = None
    reliability: Optional[float] = None
