from datetime import date
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.ids import generate_id, generate_scan_invoice_id, today_iso, utcnow
from app.models.invoice import Invoice, InvoiceItem
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.schemas.invoice import ConfirmInvoiceLine, InvoiceOut, InvoiceProductOut
from app.services.openai_service import OpenAIService, get_openai_service


def invoice_to_schema(
    invoice: Invoice,
    *,
    scan_source: str | None = None,
    scan_message: str | None = None,
) -> InvoiceOut:
    return InvoiceOut(
        id=invoice.id,
        supplier=invoice.supplier,
        date=invoice.date.isoformat(),
        products=[
            InvoiceProductOut(
                name=item.name,
                quantity=item.quantity,
                price=item.price,
                confidence=item.confidence,
            )
            for item in invoice.items
        ],
        total=invoice.total,
        status=invoice.status,  # type: ignore[arg-type]
        business_id=invoice.business_id,
        scan_source=scan_source,
        scan_message=scan_message,
    )


def list_invoices(db: Session, business_id: str) -> list[InvoiceOut]:
    invoices = db.scalars(
        select(Invoice)
        .where(Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
        .order_by(Invoice.date.desc(), Invoice.id.desc())
    ).all()
    # Hide internal price-history seed invoices from the operational invoice list
    visible = [inv for inv in invoices if not str(inv.id).startswith("PHIST-")]
    return [invoice_to_schema(inv) for inv in visible]


def get_invoice(db: Session, business_id: str, invoice_id: str) -> InvoiceOut:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice_to_schema(invoice)


_DEMO_PRODUCT_NAMES = {"cement 25kg", "bricks", "sand 50kg", "steel rebar"}


def _looks_like_construction_demo(supplier: str, product_names: list[str]) -> bool:
    supplier_l = (supplier or "").strip().lower()
    names = {n.strip().lower() for n in product_names}
    if supplier_l in {"abc material", "abc material sh.p.k."} and names & _DEMO_PRODUCT_NAMES:
        return True
    if len(names & _DEMO_PRODUCT_NAMES) >= 2:
        return True
    return False


async def upload_invoice(
    db: Session,
    business_id: str,
    file: UploadFile,
    openai: OpenAIService | None = None,
) -> InvoiceOut:
    settings = get_settings()
    openai = openai or get_openai_service()

    content_type = file.content_type or "application/octet-stream"
    filename = file.filename or "invoice.bin"
    lower = filename.lower()
    is_image = content_type.startswith("image/") or lower.endswith(
        (".png", ".jpg", ".jpeg", ".webp", ".gif")
    )
    is_pdf = (
        content_type == "application/pdf"
        or "pdf" in content_type
        or lower.endswith(".pdf")
    )
    if not (is_image or is_pdf):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only image (PNG/JPG/WEBP) or PDF files are supported",
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")

    if len(file_bytes) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File too large (max 20MB)",
        )

    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    invoice_id = generate_scan_invoice_id()
    safe_name = filename.replace("/", "_")
    dest = upload_dir / f"{invoice_id}_{safe_name}"
    dest.write_bytes(file_bytes)

    try:
        extraction = await openai.extract_invoice(
            file_bytes=file_bytes,
            filename=safe_name,
            mime=content_type,
        )
    except Exception as exc:  # noqa: BLE001
        # Do not create a fake invoice — surface the real failure to the UI
        if dest.exists():
            try:
                dest.unlink()
            except OSError:
                pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc) or "Invoice scan failed",
        ) from exc

    extracted = extraction.invoice
    product_names = [p.name for p in extracted.products]
    if (
        extraction.source == "mock"
        or _looks_like_construction_demo(extracted.supplier, product_names)
    ):
        if dest.exists():
            try:
                dest.unlink()
            except OSError:
                pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Invoice scan returned demo construction data "
                "instead of a real AI result. Check AI configuration and USE_MOCK_AI=false."
            ),
        )

    try:
        inv_date = date.fromisoformat(extracted.date)
    except ValueError:
        inv_date = date.fromisoformat(today_iso())

    invoice = Invoice(
        id=invoice_id,
        business_id=business_id,
        supplier=extracted.supplier,
        date=inv_date,
        total=float(extracted.total),
        status=extracted.status if extracted.status in {"pending", "processed"} else "processed",
        raw_file_path=str(dest),
        created_at=utcnow(),
    )
    db.add(invoice)
    for line in extracted.products:
        db.add(
            InvoiceItem(
                invoice_id=invoice_id,
                name=line.name,
                quantity=float(line.quantity),
                price=float(line.price),
                confidence=float(line.confidence) if line.confidence is not None else None,
            )
        )
    db.commit()
    saved = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(selectinload(Invoice.items))
    )
    return invoice_to_schema(
        saved,  # type: ignore[arg-type]
        scan_source=extraction.source,
        scan_message=extraction.message,
    )


def confirm_invoice(
    db: Session,
    business_id: str,
    invoice_id: str,
    *,
    lines: list[ConfirmInvoiceLine] | None = None,
) -> dict:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if invoice.status == "confirmed":
        return {"ok": True}

    expiry_by_name: dict[str, date | None] = {}
    if lines:
        for line in lines:
            expiry_by_name[line.name.strip().lower()] = line.expires_at

    for item in invoice.items:
        product = db.scalar(
            select(Product).where(
                Product.business_id == business_id,
                func.lower(Product.name) == item.name.lower(),
            )
        )
        qty = int(round(item.quantity))
        line_expiry = expiry_by_name.get(item.name.strip().lower())

        if product is None:
            product = Product(
                id=generate_id("prd"),
                business_id=business_id,
                name=item.name,
                category="Market",
                stock=qty,
                purchase_price=float(item.price),
                selling_price=round(float(item.price) * 1.25, 2),
                unit=None,
                supplier_id=None,
                expires_at=line_expiry,
                created_at=utcnow(),
            )
            db.add(product)
            db.flush()
        else:
            if line_expiry is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Expiry date is required when restocking existing product "
                        f"'{item.name}'"
                    ),
                )
            product.stock += qty
            product.purchase_price = float(item.price)
            product.expires_at = line_expiry

        db.add(
            StockMovement(
                business_id=business_id,
                product_id=product.id,
                product_name=product.name,
                quantity=qty,
                date=invoice.date,
                type="in",
                created_at=utcnow(),
            )
        )

    invoice.status = "confirmed"
    db.commit()
    return {"ok": True}
