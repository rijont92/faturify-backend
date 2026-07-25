from fastapi import APIRouter

from app.core.deps import CurrentBusiness, DbSession
from app.schemas.analytics import StockMovementOut
from app.services import inventory_service

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("/movements", response_model=list[StockMovementOut])
def list_movements(db: DbSession, business: CurrentBusiness) -> list[StockMovementOut]:
    return inventory_service.list_stock_movements(db, business.id)
