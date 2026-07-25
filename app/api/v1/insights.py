from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentBusiness, DbSession
from app.models.product import Product
from app.schemas.insight import AIInsightOut
from app.services import insight_service
from app.services.dashboard_bootstrap_service import generate_inventory_insights

router = APIRouter(prefix="/insights", tags=["insights"])


class InsightsRefreshResponse(BaseModel):
    source: str
    insights: list[AIInsightOut]
    message: str


class AiStatusOut(BaseModel):
    openaiConfigured: bool
    openaiEnabled: bool
    useMockAi: bool
    model: str
    visionModel: str
    mode: str
    message: str


@router.get("/ai-status", response_model=AiStatusOut)
def get_ai_status() -> AiStatusOut:
    return AiStatusOut(**insight_service.ai_status())


@router.get("", response_model=list[AIInsightOut])
def list_insights(db: DbSession, business: CurrentBusiness) -> list[AIInsightOut]:
    rows = insight_service.list_insights(db, business.id)
    if rows:
        return rows
    # Auto-generate local insights when empty (OpenAI runs on Refresh)
    products = list(
        db.scalars(select(Product).where(Product.business_id == business.id)).all()
    )
    if products:
        generate_inventory_insights(db, business.id, products)
        db.commit()
        return insight_service.list_insights(db, business.id)
    return []


@router.post("/refresh", response_model=InsightsRefreshResponse)
async def refresh_insights(
    db: DbSession, business: CurrentBusiness
) -> InsightsRefreshResponse:
    insights, source = await insight_service.regenerate_insights(
        db, business, prefer_openai=True
    )
    if source == "openai":
        message = f"Generated {len(insights)} insights with OpenAI."
    else:
        status = insight_service.ai_status()
        message = (
            f"Generated {len(insights)} local insights. {status['message']}"
        )
    return InsightsRefreshResponse(source=source, insights=insights, message=message)
