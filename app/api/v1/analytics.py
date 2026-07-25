from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentBusiness, DbSession
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.schemas.analytics import ChartDataPointOut, PriceHistoryOut

router = APIRouter(prefix="/analytics", tags=["analytics"])

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@router.get("/sales-trend", response_model=list[ChartDataPointOut])
def sales_trend(db: DbSession, business: CurrentBusiness) -> list[ChartDataPointOut]:
    today = date.today()
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)

    invoices = db.scalars(
        select(Invoice).where(
            Invoice.business_id == business.id,
            Invoice.date >= start,
            Invoice.date <= end,
        )
    ).all()

    totals: dict[str, float] = {d: 0.0 for d in WEEKDAYS}
    for inv in invoices:
        totals[WEEKDAYS[inv.date.weekday()]] += float(inv.total)

    return [ChartDataPointOut(name=day, value=round(totals[day], 2)) for day in WEEKDAYS]


@router.get("/stock-movement", response_model=list[ChartDataPointOut])
def stock_movement_chart(db: DbSession, business: CurrentBusiness) -> list[ChartDataPointOut]:
    today = date.today()
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)

    rows = db.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business.id,
            StockMovement.date >= start,
            StockMovement.date <= end,
        )
    ).all()

    inbound: dict[str, float] = {d: 0.0 for d in WEEKDAYS}
    outbound: dict[str, float] = {d: 0.0 for d in WEEKDAYS}
    for row in rows:
        day = WEEKDAYS[row.date.weekday()]
        if row.type == "in":
            inbound[day] += row.quantity
        elif row.type == "out":
            outbound[day] += row.quantity

    return [
        ChartDataPointOut(
            name=day,
            value=float(inbound[day]),
            secondary=float(outbound[day]),
        )
        for day in WEEKDAYS
    ]


@router.get("/revenue", response_model=list[ChartDataPointOut])
def revenue_chart(db: DbSession, business: CurrentBusiness) -> list[ChartDataPointOut]:
    year = date.today().year
    invoices = db.scalars(
        select(Invoice).where(
            Invoice.business_id == business.id,
            Invoice.date >= date(year, 1, 1),
            Invoice.date <= date(year, 12, 31),
        )
    ).all()

    monthly: dict[int, float] = defaultdict(float)
    for inv in invoices:
        monthly[inv.date.month] += float(inv.total)

    last_month = max(date.today().month, 7)
    return [
        ChartDataPointOut(name=MONTHS[m - 1], value=round(monthly.get(m, 0.0), 2))
        for m in range(1, last_month + 1)
    ]


@router.get("/price-history", response_model=list[PriceHistoryOut])
def price_history(db: DbSession, business: CurrentBusiness) -> list[PriceHistoryOut]:
    """Compare current purchase prices to earlier invoice line prices.

    `change` is ONLY purchase-price movement from invoice history.
    If there is no prior invoice price, change is 0 (UI should show no history).
    """
    products = db.scalars(
        select(Product).where(Product.business_id == business.id).order_by(Product.name)
    ).all()

    since = date.today() - timedelta(days=180)
    invoices = db.scalars(
        select(Invoice)
        .where(Invoice.business_id == business.id, Invoice.date >= since)
        .options(selectinload(Invoice.items))
        .order_by(Invoice.date.asc())
    ).all()

    earliest: dict[str, float] = {}
    latest: dict[str, float] = {}
    for inv in invoices:
        for item in inv.items:
            key = item.name.strip().lower()
            price = float(item.price or 0)
            if price <= 0:
                continue
            if key not in earliest:
                earliest[key] = price
            latest[key] = price

    rows: list[PriceHistoryOut] = []
    for product in products:
        key = product.name.strip().lower()
        previous = earliest.get(key)
        # Current = catalog purchase price (matches Purchase Price column)
        current = float(product.purchase_price or 0)
        # If we have invoice history but no catalog price, fall back to latest invoice
        if current <= 0 and key in latest:
            current = latest[key]

        change = 0.0
        if previous is not None and previous > 0 and current > 0:
            change = round(((current - previous) / previous) * 100, 1)

        rows.append(
            PriceHistoryOut(
                id=product.id,
                product=product.name,
                category=product.category,
                purchase_price=float(product.purchase_price),
                selling_price=float(product.selling_price),
                previous_purchase_price=previous,
                change=change,
            )
        )
    return rows
