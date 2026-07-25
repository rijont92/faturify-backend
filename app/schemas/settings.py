from datetime import datetime
from typing import Literal, Optional

from app.schemas.common import CamelModel

DatabaseType = Literal["PostgreSQL", "MySQL", "Other"]
ConnectionStatus = Literal["Connected", "Not Connected"]

PASSWORD_MASK = "••••••••••••"


class DatabaseConnectionOut(CamelModel):
    database_type: DatabaseType
    host: str
    port: int
    database_name: str
    username: str
    password: str
    api_key: str
    status: ConnectionStatus
    last_tested_at: Optional[datetime] = None
    last_message: Optional[str] = None


class DatabaseConnectionUpdate(CamelModel):
    database_type: DatabaseType
    host: str
    port: Optional[int] = None
    database_name: str
    username: str
    password: str = ""
    api_key: str = ""
    status: ConnectionStatus = "Not Connected"
    # When true (default), a successful test also imports products into inventory
    sync_products: bool = True


class DatabaseSyncResponse(CamelModel):
    imported: int
    updated: int
    total: int
    message: str
    product_names: list[str] = []
    invoices_created: int = 0
    insights_created: int = 0
    movements_created: int = 0


class ConnectionTestResponse(CamelModel):
    status: ConnectionStatus
    message: str
    last_tested_at: Optional[datetime] = None
    synced: Optional[DatabaseSyncResponse] = None
