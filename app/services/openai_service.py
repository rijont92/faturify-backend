import base64
import json
import logging
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings
from app.core.ids import today_iso
from app.schemas.insight import AIInsightOut, InsightPriority, InsightType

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


def mock_extract_invoice() -> ExtractedInvoiceDTO:
    return ExtractedInvoiceDTO(
        supplier="ABC Material",
        date=today_iso(),
        products=[
            ExtractedLineItem(name="Cement 25kg", quantity=50, price=5, confidence=98),
            ExtractedLineItem(name="Bricks", quantity=800, price=0.25, confidence=95),
            ExtractedLineItem(name="Sand 50kg", quantity=40, price=2.8, confidence=92),
        ],
        total=462.0,
        status="pending",
    )


def mock_generate_insights(business_context: dict[str, Any] | None = None) -> list[InsightDTO]:
    name = (business_context or {}).get("business_name", "your business")
    return [
        InsightDTO(
            type="restock",
            title="Restock Recommendation",
            description=f"Cement 25kg will run out in 5 days at {name}. Recommended order: 200 units.",
            priority="high",
        ),
        InsightDTO(
            type="dead_stock",
            title="Dead Stock Alert",
            description="Paint Red has no sales for 60 days. Create discount.",
            priority="medium",
        ),
        InsightDTO(
            type="price_alert",
            title="Price Alert",
            description="Steel increased by 14% compared to last month.",
            priority="high",
        ),
        InsightDTO(
            type="expiry",
            title="Expiry Alert",
            description="Vitamin C expires in 20 days.",
            priority="critical",
        ),
        InsightDTO(
            type="stock_prediction",
            title="Stock Prediction",
            description=(
                "Bricks demand is expected to rise 22% next week based on "
                "seasonal construction trends in Prishtina."
            ),
            priority="medium",
        ),
        InsightDTO(
            type="supplier",
            title="Supplier Analysis",
            description="ABC Material delivers 18% faster than Metalurgjia Kosova on cement orders.",
            priority="low",
        ),
        InsightDTO(
            type="sales_forecast",
            title="Sales Forecast",
            description=(
                "Projected revenue for August: €48,200 — up 9% from July based on invoice velocity."
            ),
            priority="medium",
        ),
    ]


EXTRACTION_PROMPT = """
You are an invoice OCR assistant for Faturify (Kosovo SMB inventory).
Extract structured data from the attached invoice image/PDF.
Return ONLY valid JSON with this exact shape:
{
  "supplier": "string",
  "date": "YYYY-MM-DD",
  "products": [
    {"name": "string", "quantity": number, "price": number, "confidence": number}
  ],
  "total": number,
  "status": "pending"
}
confidence is 0-100. price is unit price. Do not wrap in markdown.
""".strip()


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
        self, file_bytes: bytes, filename: str, mime: str
    ) -> ExtractedInvoiceDTO:
        if not self.enabled or self.client is None:
            return mock_extract_invoice()

        try:
            b64 = base64.b64encode(file_bytes).decode("utf-8")
            data_url = f"data:{mime};base64,{b64}"
            response = self.client.chat.completions.create(
                model=self.settings.OPENAI_VISION_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": EXTRACTION_PROMPT},
                            {
                                "type": "image_url",
                                "image_url": {"url": data_url},
                            },
                        ],
                    }
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
            return ExtractedInvoiceDTO.model_validate(data)
        except (ValidationError, json.JSONDecodeError, Exception) as exc:  # noqa: BLE001
            logger.warning("OpenAI invoice extraction failed, using mock: %s", exc)
            return mock_extract_invoice()

    async def generate_insights(self, business_context: dict[str, Any]) -> list[InsightDTO]:
        if not self.enabled or self.client is None:
            return mock_generate_insights(business_context)

        try:
            system = (
                "You are Faturify, an inventory intelligence assistant for Kosovo SMBs. "
                "Return ONLY valid JSON with key 'insights' (array). "
                "Each insight must have: "
                'type (restock|dead_stock|price_alert|expiry|sales_forecast|supplier|stock_prediction), '
                "title, description, priority (low|medium|high|critical). "
                "Use the provided business context (products, low stock, invoices, suppliers). "
                "Write concrete, actionable recommendations with product names and numbers when possible. "
                "Generate 4 to 8 insights. Prefer EUR currency. Do not invent unrelated products."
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


def get_openai_service() -> OpenAIService:
    from app.core.config import get_settings

    return OpenAIService(get_settings())
