from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    auth,
    dashboard,
    insights,
    inventory,
    invoices,
    products,
    reports,
    settings,
    suppliers,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(products.router)
api_router.include_router(invoices.router)
api_router.include_router(insights.router)
api_router.include_router(suppliers.router)
api_router.include_router(inventory.router)
api_router.include_router(analytics.router)
api_router.include_router(reports.router)
api_router.include_router(settings.router)


@api_router.get("/health")
def api_health() -> dict[str, str]:
    return {"status": "ok"}
