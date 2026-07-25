from typing import Literal, Optional

from app.schemas.common import CamelModel

InvoiceStatus = Literal["processed", "pending", "failed", "confirmed"]


class InvoiceProductOut(CamelModel):
    name: str
    quantity: float
    price: float
    confidence: Optional[float] = None


class InvoiceOut(CamelModel):
    id: str
    supplier: str
    date: str
    products: list[InvoiceProductOut]
    total: float
    status: InvoiceStatus
    business_id: Optional[str] = None
    scan_source: Optional[str] = None
    scan_message: Optional[str] = None


class ConfirmInvoiceRequest(CamelModel):
    invoice_id: Optional[str] = None


class OkResponse(CamelModel):
    ok: bool = True
