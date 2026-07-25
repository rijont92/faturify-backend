from fastapi import APIRouter

from app.core.deps import CurrentBusiness, DbSession
from app.schemas.settings import (
    ConnectionTestResponse,
    DatabaseConnectionOut,
    DatabaseConnectionUpdate,
    DatabaseSyncResponse,
)
from app.services import db_connection_service

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/database", response_model=DatabaseConnectionOut)
def get_database(db: DbSession, business: CurrentBusiness) -> DatabaseConnectionOut:
    return db_connection_service.get_database_connection(db, business.id)


@router.put("/database", response_model=DatabaseConnectionOut)
def put_database(
    payload: DatabaseConnectionUpdate,
    db: DbSession,
    business: CurrentBusiness,
) -> DatabaseConnectionOut:
    return db_connection_service.upsert_database_connection(db, business.id, payload)


@router.post("/database/test", response_model=ConnectionTestResponse)
def test_database(
    payload: DatabaseConnectionUpdate,
    db: DbSession,
    business: CurrentBusiness,
) -> ConnectionTestResponse:
    return db_connection_service.test_database_connection(db, business.id, payload)


@router.post("/database/sync", response_model=DatabaseSyncResponse)
def sync_database(db: DbSession, business: CurrentBusiness) -> DatabaseSyncResponse:
    """Import products from the connected external ERP database into inventory."""
    return db_connection_service.sync_products_from_external_db(db, business.id)
