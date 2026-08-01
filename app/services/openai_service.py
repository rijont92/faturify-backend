import base64
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings
from app.core.ids import today_iso
from app.schemas.insight import InsightPriority, InsightType

logger = logging.getLogger(__name__)


class ExtractedLineItem(BaseModel):
    name: str
    quantity: float
    price: float
    confidence: Optional[float] = Field(default=90)


class ExtractedInvoiceDTO(BaseModel):
    supplier: str
    date: str
    products: list[ExtractedLineItem]
    total: float
    status: str = "pending"


class InsightDTO(BaseModel):
    type: InsightType
    title: str
    description: str
    priority: InsightPriority


@dataclass
class InvoiceExtractionResult:
    invoice: ExtractedInvoiceDTO
    source: str  # "openai"
    message: str = ""


def mock_generate_insights(business_context: dict[str, Any] | None = None) -> list[InsightDTO]:
    name = (business_context or {}).get("business_name", "your business")
    return [
        InsightDTO(
            type="restock",
            title="Restock Recommendation",
            description=f"Low-stock items need reorder attention at {name}.",
            priority="high",
        ),
        InsightDTO(
            type="sales_forecast",
            title="Sales Forecast",
            description="Review recent invoice velocity to plan next week's orders.",
            priority="medium",
        ),
    ]


EXTRACTION_PROMPT = """
You are an invoice OCR assistant for Faturify (Kosovo SMB inventory / market businesses).
Extract structured data from the attached invoice image.
Return ONLY valid JSON with this exact shape:
{
  "supplier": "string",
  "date": "YYYY-MM-DD",
  "products": [
    {"name": "string", "quantity": number, "price": number, "confidence": number}
  ],
  "total": number,
  "status": "processed"
}
Rules:
- confidence is 0-100 for each line item
- price is UNIT price (not line total)
- quantity is numeric
- if date is missing/unreadable use today's date in YYYY-MM-DD
- if total missing, sum quantity*price
- use product names as written on the invoice
- do not invent products that are not on the invoice
- do not wrap in markdown
""".strip()


def _normalize_mime(mime: str, filename: str) -> str:
    mime = (mime or "").lower().strip()
    lower_name = filename.lower()
    if mime in {"application/octet-stream", "", "binary/octet-stream"}:
        if lower_name.endswith(".pdf"):
            return "application/pdf"
        if lower_name.endswith(".png"):
            return "image/png"
        if lower_name.endswith((".jpg", ".jpeg")):
            return "image/jpeg"
        if lower_name.endswith(".webp"):
            return "image/webp"
    return mime or "application/octet-stream"


def _pdf_first_page_png(file_bytes: bytes) -> tuple[bytes, str]:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "PDF scanning requires PyMuPDF. Install with: pip install pymupdf"
        ) from exc

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    if doc.page_count < 1:
        raise ValueError("PDF has no pages")
    page = doc.load_page(0)
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    return pix.tobytes("png"), "image/png"


def prepare_invoice_image(file_bytes: bytes, filename: str, mime: str) -> tuple[bytes, str]:
    mime = _normalize_mime(mime, filename)
    if mime == "application/pdf" or filename.lower().endswith(".pdf"):
        return _pdf_first_page_png(file_bytes)
    if not mime.startswith("image/"):
        raise ValueError(f"Unsupported file type: {mime or 'unknown'}")
    return file_bytes, mime


def parse_extraction_payload(data: dict[str, Any]) -> ExtractedInvoiceDTO:
    products_raw = data.get("products") or data.get("items") or data.get("lineItems") or []
    products: list[ExtractedLineItem] = []
    for item in products_raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("product") or "").strip()
        if not name:
            continue
        try:
            qty = float(item.get("quantity", item.get("qty", 0)) or 0)
        except (TypeError, ValueError):
            qty = 0.0
        try:
            price = float(item.get("price", item.get("unitPrice", item.get("unit_price", 0))) or 0)
        except (TypeError, ValueError):
            price = 0.0
        try:
            confidence = float(item.get("confidence", 90) or 90)
        except (TypeError, ValueError):
            confidence = 90.0
        products.append(
            ExtractedLineItem(
                name=name,
                quantity=qty,
                price=price,
                confidence=max(0.0, min(100.0, confidence)),
            )
        )

    supplier = str(data.get("supplier") or data.get("vendor") or "").strip()
    date_raw = str(data.get("date") or today_iso()).strip()
    if re.match(r"^\d{2}/\d{2}/\d{4}$", date_raw):
        d, m, y = date_raw.split("/")
        date_raw = f"{y}-{m}-{d}"
    try:
        total = float(data.get("total") or 0)
    except (TypeError, ValueError):
        total = 0.0
    if total <= 0 and products:
        total = round(sum(p.quantity * p.price for p in products), 2)

    status = str(data.get("status") or "processed")
    if status not in {"pending", "processed"}:
        status = "processed"

    if not products:
        raise ValueError("No line items could be read from this invoice")
    if not supplier:
        raise ValueError("Supplier name could not be read from this invoice")

    return ExtractedInvoiceDTO(
        supplier=supplier,
        date=date_raw,
        products=products,
        total=total,
        status=status,
    )


class OpenAIService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.enabled = settings.openai_enabled
        self.client = None
        if self.enabled:
            try:
                from openai import OpenAI

                self.client = OpenAI(api_key=settings.OPENAI_API_KEY)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to init OpenAI client: %s", exc)
                self.enabled = False
                self.client = None

    async def extract_invoice(
        self,
        file_bytes: bytes,
        filename: str,
        mime: str,
    ) -> InvoiceExtractionResult:
        """Extract invoice with OpenAI Vision. Never returns fake demo products."""
        if not self.enabled or self.client is None:
            raise RuntimeError(
                "AI invoice scanning is not enabled. "
                "Configure the AI key and set USE_MOCK_AI=false in backend .env, then restart the API."
            )

        try:
            image_bytes, image_mime = prepare_invoice_image(file_bytes, filename, mime)
            b64 = base64.b64encode(image_bytes).decode("utf-8")
            data_url = f"data:{image_mime};base64,{b64}"
            response = self.client.chat.completions.create(
                model=self.settings.OPENAI_VISION_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": EXTRACTION_PROMPT},
                            {
                                "type": "image_url",
                                "image_url": {"url": data_url, "detail": "high"},
                            },
                        ],
                    }
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError("OpenAI returned non-object JSON")
            invoice = parse_extraction_payload(data)
            return InvoiceExtractionResult(
                invoice=invoice,
                source="openai",
                message="Scanned with AI analyze",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI invoice extraction failed: %s", exc)
            raise RuntimeError(f"AI analyze failed: {exc}") from exc

    async def generate_insights(self, business_context: dict[str, Any]) -> list[InsightDTO]:
        if not self.enabled or self.client is None:
            return mock_generate_insights(business_context)

        try:
            system = (
                "You are Faturify, an inventory intelligence assistant for Kosovo / Albania SMBs. "
                "Return ONLY valid JSON with key 'insights' (array of 10 to 14 items). "
                "Each insight must have: type, title, description, priority. "
                "Allowed types: restock, dead_stock, price_alert, expiry, sales_forecast, "
                "supplier, stock_prediction, profit. "
                "Priorities: low|medium|high|critical. "
                "IMPORTANT: Include AT LEAST one insight for EACH of these types when data allows: "
                "stock_prediction, dead_stock, sales_forecast, expiry, supplier, profit, restock. "
                "Prefer 2 insights for expiry and stock_prediction when many products qualify. "
                "Write descriptions as structured bullet lists with product names, numbers, days, € amounts, "
                "and a clear recommendation line. Write everything in English only (do not use Albanian). "
                "Use EUR. Use only products/suppliers from the context. Do not invent SKUs."
            )
            response = self.client.chat.completions.create(
                model=self.settings.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": (
                            "Generate AI inventory insights for this business context:\n"
                            + json.dumps(business_context, default=str)
                        ),
                    },
                ],
                response_format={"type": "json_object"},
                temperature=0.4,
            )
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
            items = data if isinstance(data, list) else data.get("insights", [])
            if not isinstance(items, list):
                raise ValueError("insights payload is not a list")
            parsed: list[InsightDTO] = []
            for item in items:
                try:
                    parsed.append(InsightDTO.model_validate(item))
                except ValidationError:
                    continue
            if not parsed:
                raise ValueError("no valid insights returned")
            return parsed
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI insights generation failed, using mock: %s", exc)
            return mock_generate_insights(business_context)

    async def business_chat(
        self, business_context: dict[str, Any], question: str
    ) -> str:
        """Answer an owner question using inventory + insight context."""
        if not self.enabled or self.client is None:
            raise RuntimeError(
                "AI chat is not enabled. Configure the AI key and set USE_MOCK_AI=false, then restart."
            )
        system = (
            "You are Faturify AI Business Chat for Kosovo SMB owners (grocery / retail).\n"
            "Use ONLY the provided business context JSON. Never invent products or numbers.\n"
            "Language: always answer in English (do not use Albanian, even if the question is asked in Albanian).\n"
            "Be concrete: name products, stock units, € blocked capital, and 90-day sales when present.\n"
            "Context map (priority order when answering):\n"
            "1) insights_by_type / current_insights — already computed AI Insights cards\n"
            "2) dead_stock_products — products with high stock and weak sales (last 90 days)\n"
            "3) low_stock_products, expiring_products, products, recent_stock_movements, suppliers\n"
            "Topic routing:\n"
            "- dead stock / 'stok i vdekur' / 'mall që rri' / 'bllokon kapital' → "
            "use dead_stock_products AND insights_by_type.dead_stock. "
            "List the product names with stock and blocked capital. "
            "Do NOT say data is missing if those arrays are non-empty.\n"
            "- low stock / mungesë → low_stock_products\n"
            "- expiry / skadencë → expiring_products (do not confuse with dead stock)\n"
            "- profit / margin → products[].marginPercent / profitPerUnit\n"
            "- suppliers → suppliers + insights_by_type.supplier\n"
            "If the relevant list is empty, say clearly that none were detected — "
            "do not give generic advice about expiry when asked about dead stock.\n"
            "Format: short answer with a numbered list when multiple products, "
            "then one clear recommendation."
        )
        # Keep the prompt focused: chat cares most about insights + dead stock summaries
        chat_context = {
            "business_name": business_context.get("business_name"),
            "business_category": business_context.get("business_category"),
            "market": business_context.get("market"),
            "currency": business_context.get("currency"),
            "product_count": business_context.get("product_count"),
            "dead_stock_products": business_context.get("dead_stock_products") or [],
            "low_stock_products": business_context.get("low_stock_products") or [],
            "expiring_products": business_context.get("expiring_products") or [],
            "insights_by_type": business_context.get("insights_by_type") or {},
            "current_insights": business_context.get("current_insights") or [],
            "suppliers": business_context.get("suppliers") or [],
            "products": business_context.get("products") or [],
            "recent_invoices": business_context.get("recent_invoices") or [],
        }
        response = self.client.chat.completions.create(
            model=self.settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": (
                        f"Business context:\n{json.dumps(chat_context, default=str)}\n\n"
                        f"Owner question: {question}"
                    ),
                },
            ],
            temperature=0.2,
        )
        return (response.choices[0].message.content or "").strip() or (
            "I did not see enough data to answer. Sync the inventory and try again."
        )


def get_openai_service() -> OpenAIService:
    from app.core.config import get_settings

    return OpenAIService(get_settings())
