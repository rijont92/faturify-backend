from typing import Literal

from app.schemas.common import CamelModel

InsightType = Literal[
    "restock",
    "dead_stock",
    "price_alert",
    "expiry",
    "sales_forecast",
    "supplier",
    "stock_prediction",
    "profit",
]

InsightPriority = Literal["low", "medium", "high", "critical"]


class AIInsightOut(CamelModel):
    id: str
    type: InsightType
    title: str
    description: str
    priority: InsightPriority
