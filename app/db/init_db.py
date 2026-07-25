"""Create tables if migrations have not been applied (dev convenience)."""

from app.db.base import Base
from app.db.session import engine

# Import models so metadata is populated
from app.models import (  # noqa: F401
    AIInsight,
    Business,
    DatabaseConnection,
    Invoice,
    InvoiceItem,
    Product,
    StockMovement,
    Supplier,
    User,
)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
