from fastapi import APIRouter, File, UploadFile

from app.core.deps import CurrentBusiness, DbSession
from app.schemas.invoice import ConfirmInvoiceRequest, InvoiceOut, OkResponse
from app.services import invoice_service

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.get("", response_model=list[InvoiceOut])
def list_invoices(db: DbSession, business: CurrentBusiness) -> list[InvoiceOut]:
    return invoice_service.list_invoices(db, business.id)


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: str, db: DbSession, business: CurrentBusiness) -> InvoiceOut:
    return invoice_service.get_invoice(db, business.id, invoice_id)


@router.post("/upload", response_model=InvoiceOut)
async def upload_invoice(
    db: DbSession,
    business: CurrentBusiness,
    file: UploadFile = File(...),
) -> InvoiceOut:
    return await invoice_service.upload_invoice(db, business.id, file)


@router.post("/{invoice_id}/confirm", response_model=OkResponse)
def confirm_invoice(
    invoice_id: str,
    db: DbSession,
    business: CurrentBusiness,
    payload: ConfirmInvoiceRequest | None = None,
) -> OkResponse:
    result = invoice_service.confirm_invoice(
        db,
        business.id,
        invoice_id,
        lines=payload.lines if payload else None,
    )
    return OkResponse(ok=result["ok"])
