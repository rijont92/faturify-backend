from datetime import date
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.ids import derive_product_status, generate_id, generate_scan_invoice_id, today_iso, utcnow
from app.models.invoice import Invoice, InvoiceItem
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.schemas.invoice import InvoiceOut, InvoiceProductOut
from app.services.openai_service import OpenAIService, get_openai_service


def invoice_to_schema(invoice: Invoice) -> InvoiceOut:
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
    )


def list_invoices(db: Session, business_id: str) -> list[InvoiceOut]:
    invoices = db.scalars(
        select(Invoice)
        .where(Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
        .order_by(Invoice.date.desc(), Invoice.id.desc())
    ).all()
    return [invoice_to_schema(inv) for inv in invoices]


def get_invoice(db: Session, business_id: str, invoice_id: str) -> InvoiceOut:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice_to_schema(invoice)


async def upload_invoice(
    db: Session,
    business_id: str,
    file: UploadFile,
    openai: OpenAIService | None = None,
) -> InvoiceOut:
    settings = get_settings()
    openai = openai or get_openai_service()

    content_type = file.content_type or "application/octet-stream"
    allowed_prefixes = ("image/", "application/pdf")
    if not (
        content_type.startswith("image/")
        or content_type == "application/pdf"
        or any(content_type.startswith(p) for p in allowed_prefixes)
    ):
        # Still allow common PDF alias
        if "pdf" not in content_type and not content_type.startswith("image/"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only image or PDF files are supported",
            )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")

    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    invoice_id = generate_scan_invoice_id()
    safe_name = (file.filename or "invoice.bin").replace("/", "_")
    dest = upload_dir / f"{invoice_id}_{safe_name}"
    dest.write_bytes(file_bytes)

    extracted = await openai.extract_invoice(
        file_bytes=file_bytes,
        filename=safe_name,
        mime=content_type,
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
        status=extracted.status if extracted.status in {"pending", "processed"} else "pending",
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
    return get_invoice(db, business_id, invoice_id)


def confirm_invoice(db: Session, business_id: str, invoice_id: str) -> dict[str, bool]:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.business_id == business_id)
        .options(selectinload(Invoice.items))
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if invoice.status == "confirmed":
        return {"ok": True}

    for item in invoice.items:
        product = db.scalar(
            select(Product).where(
                Product.business_id == business_id,
                func.lower(Product.name) == item.name.lower(),
            )
        )
        qty = int(round(item.quantity))
        if product is None:
            product = Product(
                id=generate_id("prd"),
                business_id=business_id,
                name=item.name,
                category="General",
                stock=qty,
                purchase_price=float(item.price),
                selling_price=round(float(item.price) * 1.25, 2),
                unit=None,
                supplier_id=None,
                created_at=utcnow(),
            )
            db.add(product)
            db.flush()
        else:
            product.stock += qty
            product.purchase_price = float(item.price)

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
