from typing import Optional

from app.schemas.common import CamelModel


class StockMovementOut(CamelModel):
    product_id: str
    product_name: Optional[str] = None
    quantity: int
    date: str
    type: str


class DashboardStatsOut(CamelModel):
    total_products: int
    todays_invoices: int
    low_stock_items: int
    ai_alerts: int


class ChartDataPointOut(CamelModel):
    name: str
    value: float
    secondary: Optional[float] = None


class PriceHistoryOut(CamelModel):
    id: str
    product: str
    category: str
    purchase_price: float
    selling_price: float
    previous_purchase_price: Optional[float] = None
    change: float


class ReportSummaryOut(CamelModel):
    id: str
    title: str
    description: str
    generated_at: str
    summary: dict[str, str | int | float]


class ReportDetailOut(ReportSummaryOut):
    details: dict
