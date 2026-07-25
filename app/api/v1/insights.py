from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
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


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class ChatResponse(BaseModel):
    answer: str
    source: str


@router.get("/ai-status", response_model=AiStatusOut)
def get_ai_status() -> AiStatusOut:
    return AiStatusOut(**insight_service.ai_status())


@router.get("", response_model=list[AIInsightOut])
def list_insights(db: DbSession, business: CurrentBusiness) -> list[AIInsightOut]:
    rows = insight_service.list_insights(db, business.id)
    if rows:
        return rows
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
        message = f"Generated {len(insights)} insights with AI analyze."
    else:
        status_info = insight_service.ai_status()
        message = f"Generated {len(insights)} local insights. {status_info['message']}"
    return InsightsRefreshResponse(source=source, insights=insights, message=message)


@router.post("/chat", response_model=ChatResponse)
async def business_chat(
    payload: ChatRequest,
    db: DbSession,
    business: CurrentBusiness,
) -> ChatResponse:
    try:
        result = await insight_service.ask_business_chat(db, business, payload.question)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc) or "AI chat failed",
        ) from exc
    return ChatResponse(answer=result["answer"], source=result["source"])
