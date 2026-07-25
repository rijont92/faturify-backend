import logging
import re
from urllib.parse import quote_plus

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import generate_id, utcnow
from app.models.database_connection import DatabaseConnection
from app.models.product import Product
from app.schemas.settings import (
    PASSWORD_MASK,
    ConnectionTestResponse,
    DatabaseConnectionOut,
    DatabaseConnectionUpdate,
    DatabaseSyncResponse,
)

logger = logging.getLogger(__name__)

DEFAULT_PORTS = {
    "PostgreSQL": 5432,
    "MySQL": 3306,
    "Other": 5432,
}

_MASK_RE = re.compile(r"^[•*]+$")


def _is_masked_secret(value: str | None) -> bool:
    if value is None or value == "":
        return True
    return bool(_MASK_RE.match(value.strip()))


def _default_port(database_type: str, port: int | None) -> int:
    if port is not None and port > 0:
        return port
    return DEFAULT_PORTS.get(database_type, 5432)


def _parse_host_port(host: str, port: int | None, database_type: str) -> tuple[str, int]:
    host = (host or "").strip()
    if not host:
        return host, _default_port(database_type, port)

    # Support host:port in the host field
    if host.count(":") == 1 and not host.startswith("["):
        maybe_host, maybe_port = host.rsplit(":", 1)
        if maybe_port.isdigit():
            return maybe_host, int(maybe_port)

    return host, _default_port(database_type, port)


def _mask_secret(value: str | None) -> str:
    if not value:
        return ""
    return PASSWORD_MASK


def _to_out(row: DatabaseConnection, *, mask_secrets: bool = True) -> DatabaseConnectionOut:
    return DatabaseConnectionOut(
        database_type=row.database_type,  # type: ignore[arg-type]
        host=row.host,
        port=row.port or DEFAULT_PORTS.get(row.database_type, 5432),
        database_name=row.database_name,
        username=row.username,
        password=_mask_secret(row.password) if mask_secrets else row.password,
        api_key=_mask_secret(row.api_key) if mask_secrets else row.api_key,
        status=row.status,  # type: ignore[arg-type]
        last_tested_at=row.last_tested_at,
        last_message=row.last_message,
    )


def _resolve_secret(
    incoming: str | None,
    stored: str | None,
    *,
    field_name: str,
) -> str:
    if _is_masked_secret(incoming):
        return stored or ""
    return incoming or ""


def _build_sqlalchemy_url(
    database_type: str,
    host: str,
    port: int,
    database_name: str,
    username: str,
    password: str,
) -> str:
    user_q = quote_plus(username)
    pass_q = quote_plus(password)
    db_q = quote_plus(database_name)

    if database_type == "PostgreSQL":
        return f"postgresql+psycopg://{user_q}:{pass_q}@{host}:{port}/{db_q}"
    if database_type == "MySQL":
        return f"mysql+pymysql://{user_q}:{pass_q}@{host}:{port}/{db_q}"
    raise ValueError(
        "Live connection test supports PostgreSQL and MySQL only. "
        "Choose one of those types or save the config without testing."
    )


def probe_sql_connection(
    database_type: str,
    host: str,
    port: int,
    database_name: str,
    username: str,
    password: str,
    *,
    timeout_seconds: int | None = None,
) -> ConnectionTestResponse:
    """Open a real TCP + SQL connection and run SELECT 1."""
    now = utcnow()
    timeout = timeout_seconds or get_settings().DB_CONNECTION_TIMEOUT_SECONDS

    if not host or not database_name or not username:
        return ConnectionTestResponse(
            status="Not Connected",
            message="Host, database name, and username are required",
            last_tested_at=now,
        )

    if database_type == "Other":
        return ConnectionTestResponse(
            status="Not Connected",
            message="Live probe supports PostgreSQL and MySQL only",
            last_tested_at=now,
        )

    try:
        url = _build_sqlalchemy_url(
            database_type, host, port, database_name, username, password
        )
    except ValueError as exc:
        return ConnectionTestResponse(
            status="Not Connected",
            message=str(exc),
            last_tested_at=now,
        )

    connect_args: dict = {}
    if database_type == "PostgreSQL":
        connect_args["connect_timeout"] = timeout
    elif database_type == "MySQL":
        connect_args["connect_timeout"] = timeout

    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        connect_args=connect_args,
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return ConnectionTestResponse(
            status="Connected",
            message=f"Connected to {database_type} at {host}:{port}/{database_name}",
            last_tested_at=now,
        )
    except Exception as exc:  # noqa: BLE001 — surface sanitized driver errors
        # Avoid leaking credentials that may appear in some driver messages
        raw = str(exc).replace(password, "***") if password else str(exc)
        message = raw.split("\n")[0][:400]
        logger.info(
            "External DB probe failed type=%s host=%s:%s db=%s err=%s",
            database_type,
            host,
            port,
            database_name,
            message,
        )
        return ConnectionTestResponse(
            status="Not Connected",
            message=message or "Connection failed",
            last_tested_at=now,
        )
    finally:
        engine.dispose()


def get_database_connection(db: Session, business_id: str) -> DatabaseConnectionOut:
    row = db.scalar(
        select(DatabaseConnection).where(DatabaseConnection.business_id == business_id)
    )
    if row is None:
        return DatabaseConnectionOut(
            database_type="PostgreSQL",
            host="",
            port=5432,
            database_name="",
            username="",
            password="",
            api_key="",
            status="Not Connected",
            last_tested_at=None,
            last_message=None,
        )
    return _to_out(row)


def upsert_database_connection(
    db: Session, business_id: str, payload: DatabaseConnectionUpdate
) -> DatabaseConnectionOut:
    host, port = _parse_host_port(payload.host, payload.port, payload.database_type)

    logger.info(
        "Updating DB connection for business=%s type=%s host=%s:%s db=%s",
        business_id,
        payload.database_type,
        host,
        port,
        payload.database_name,
    )

    row = db.scalar(
        select(DatabaseConnection).where(DatabaseConnection.business_id == business_id)
    )

    password = _resolve_secret(
        payload.password,
        row.password if row else None,
        field_name="password",
    )
    api_key = _resolve_secret(
        payload.api_key,
        row.api_key if row else None,
        field_name="api_key",
    )

    if row is None:
        row = DatabaseConnection(
            id=generate_id("dbc"),
            business_id=business_id,
            database_type=payload.database_type,
            host=host,
            port=port,
            database_name=payload.database_name,
            username=payload.username,
            password=password,
            api_key=api_key,
            status=payload.status,
            updated_at=utcnow(),
        )
        db.add(row)
    else:
        # If credentials changed, clear prior Connected status unless caller retested
        credentials_changed = (
            row.host != host
            or row.port != port
            or row.database_name != payload.database_name
            or row.username != payload.username
            or (password and password != row.password)
            or row.database_type != payload.database_type
        )
        row.database_type = payload.database_type
        row.host = host
        row.port = port
        row.database_name = payload.database_name
        row.username = payload.username
        row.password = password
        row.api_key = api_key
        if credentials_changed and payload.status == "Connected":
            # Trust explicit Connected only if they just tested; still allow save of last status
            row.status = payload.status
        else:
            row.status = payload.status
        row.updated_at = utcnow()

    db.commit()
    db.refresh(row)
    return _to_out(row)


def test_database_connection(
    db: Session,
    business_id: str,
    payload: DatabaseConnectionUpdate,
    *,
    persist: bool = True,
) -> ConnectionTestResponse:
    host, port = _parse_host_port(payload.host, payload.port, payload.database_type)

    row = db.scalar(
        select(DatabaseConnection).where(DatabaseConnection.business_id == business_id)
    )
    password = _resolve_secret(
        payload.password,
        row.password if row else None,
        field_name="password",
    )
    api_key = _resolve_secret(
        payload.api_key,
        row.api_key if row else None,
        field_name="api_key",
    )

    result = probe_sql_connection(
        payload.database_type,
        host,
        port,
        payload.database_name,
        payload.username,
        password,
    )

    if persist:
        if row is None:
            row = DatabaseConnection(
                id=generate_id("dbc"),
                business_id=business_id,
                database_type=payload.database_type,
                host=host,
                port=port,
                database_name=payload.database_name,
                username=payload.username,
                password=password,
                api_key=api_key,
                status=result.status,
                last_tested_at=result.last_tested_at,
                last_message=result.message,
                updated_at=utcnow(),
            )
            db.add(row)
        else:
            row.database_type = payload.database_type
            row.host = host
            row.port = port
            row.database_name = payload.database_name
            row.username = payload.username
            if password:
                row.password = password
            if api_key or not _is_masked_secret(payload.api_key):
                row.api_key = api_key
            row.status = result.status
            row.last_tested_at = result.last_tested_at
            row.last_message = result.message
            row.updated_at = utcnow()
        db.commit()

    synced = None
    if result.status == "Connected" and payload.sync_products:
        synced = sync_products_from_external_db(db, business_id)
        result = ConnectionTestResponse(
            status=result.status,
            message=(
                f"{result.message}. {synced.message}"
                if synced.total or synced.message
                else result.message
            ),
            last_tested_at=result.last_tested_at,
            synced=synced,
        )

    return result


def _row_get(mapping: dict, *keys: str, default=None):
    lower = {str(k).lower(): v for k, v in mapping.items()}
    for key in keys:
        if key.lower() in lower and lower[key.lower()] is not None:
            return lower[key.lower()]
    return default


def _as_int(value, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_float(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def fetch_external_products(
    database_type: str,
    host: str,
    port: int,
    database_name: str,
    username: str,
    password: str,
) -> list[dict]:
    """Read product rows from the external ERP database."""
    url = _build_sqlalchemy_url(
        database_type, host, port, database_name, username, password
    )
    timeout = get_settings().DB_CONNECTION_TIMEOUT_SECONDS
    connect_args: dict = {"connect_timeout": timeout}
    engine = create_engine(url, pool_pre_ping=True, pool_size=1, max_overflow=0, connect_args=connect_args)
    try:
        with engine.connect() as conn:
            # Prefer rich market schema; fall back to name-only tables.
            try:
                result = conn.execute(
                    text(
                        """
                        SELECT id, name, category, stock, purchase_price, selling_price, unit
                        FROM products
                        ORDER BY id
                        """
                    )
                )
            except Exception:  # noqa: BLE001
                result = conn.execute(text("SELECT * FROM products"))
            return [dict(row._mapping) for row in result]
    finally:
        engine.dispose()


def sync_products_from_external_db(
    db: Session,
    business_id: str,
) -> DatabaseSyncResponse:
    """Pull products from the saved external DB into Faturify inventory."""
    row = db.scalar(
        select(DatabaseConnection).where(DatabaseConnection.business_id == business_id)
    )
    if row is None:
        return DatabaseSyncResponse(
            imported=0,
            updated=0,
            total=0,
            message="Save and test a database connection first",
            product_names=[],
        )
    if row.status != "Connected":
        return DatabaseSyncResponse(
            imported=0,
            updated=0,
            total=0,
            message="Connection is not Connected — run Test connection first",
            product_names=[],
        )

    try:
        external_rows = fetch_external_products(
            row.database_type,
            row.host,
            row.port,
            row.database_name,
            row.username,
            row.password,
        )
    except Exception as exc:  # noqa: BLE001
        message = str(exc).replace(row.password, "***") if row.password else str(exc)
        row.last_message = f"Sync failed: {message.split(chr(10))[0][:300]}"
        row.updated_at = utcnow()
        db.commit()
        return DatabaseSyncResponse(
            imported=0,
            updated=0,
            total=0,
            message=row.last_message,
            product_names=[],
        )

    imported = 0
    updated = 0
    names: list[str] = []

    for ext in external_rows:
        name = str(_row_get(ext, "name", "product_name", "title", default="") or "").strip()
        if not name:
            continue

        ext_id = _row_get(ext, "id", "product_id", "sku")
        # Per-business IDs so every account can sync the same ERP catalog
        if ext_id is not None:
            product_id = f"erp_{business_id}_{ext_id}"
            legacy_id = f"erp_{ext_id}"
        else:
            product_id = f"erp_{business_id}_{generate_id('p')}"
            legacy_id = None

        category = str(_row_get(ext, "category", default="Market") or "Market")
        stock = _as_int(_row_get(ext, "stock", "quantity", "qty"), 0)
        purchase_price = _as_float(_row_get(ext, "purchase_price", "cost", "buy_price"), 0.0)
        selling_price = _as_float(
            _row_get(ext, "selling_price", "price", "sell_price"), purchase_price
        )
        unit = _row_get(ext, "unit")
        unit_str = str(unit) if unit is not None else None

        existing = db.scalar(
            select(Product).where(
                Product.business_id == business_id,
                Product.id == product_id,
            )
        )
        # Migrate legacy global erp_{id} rows that belong to this business
        if existing is None and legacy_id is not None:
            existing = db.scalar(
                select(Product).where(
                    Product.business_id == business_id,
                    Product.id == legacy_id,
                )
            )
        # Also match by name among this business's ERP imports
        if existing is None:
            existing = db.scalar(
                select(Product).where(
                    Product.business_id == business_id,
                    Product.name == name,
                    Product.id.like("erp_%"),
                )
            )

        if existing is None:
            db.add(
                Product(
                    id=product_id,
                    business_id=business_id,
                    name=name,
                    category=category,
                    stock=stock,
                    purchase_price=purchase_price,
                    selling_price=selling_price,
                    unit=unit_str,
                    created_at=utcnow(),
                )
            )
            imported += 1
        else:
            existing.name = name
            existing.category = category
            existing.stock = stock
            existing.purchase_price = purchase_price
            existing.selling_price = selling_price
            existing.unit = unit_str
            updated += 1

        names.append(name)

    # Apply Kosovo catalog expiry windows by product name when available
    try:
        from app.seed.catalog_expiry import apply_catalog_expiry

        apply_catalog_expiry(db, business_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not apply catalog expiry dates: %s", exc)

    row.last_message = (
        f"Synced {imported + updated} products from {row.host}:{row.port}/{row.database_name} "
        f"({imported} new, {updated} updated)"
    )
    row.last_tested_at = utcnow()
    row.updated_at = utcnow()
    try:
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        message = str(exc).split("\n")[0][:300]
        logger.exception("Product sync commit failed for business=%s", business_id)
        return DatabaseSyncResponse(
            imported=0,
            updated=0,
            total=0,
            message=f"Sync failed: {message}",
            product_names=[],
        )

    # Fill invoices / insights / stock charts so Business overview works per account
    from app.services.dashboard_bootstrap_service import bootstrap_dashboard_data

    boot = bootstrap_dashboard_data(db, business_id, refresh_insights=True)
    message = (
        f"Synced {imported + updated} products from {row.host}:{row.port}/{row.database_name} "
        f"({imported} new, {updated} updated). "
        f"Dashboard ready: {boot['invoices']} invoices, {boot['insights']} insights, "
        f"{boot['movements']} stock movements."
    )
    row.last_message = message
    row.updated_at = utcnow()
    db.commit()

    return DatabaseSyncResponse(
        imported=imported,
        updated=updated,
        total=imported + updated,
        message=message,
        product_names=names,
        invoices_created=boot["invoices"],
        insights_created=boot["insights"],
        movements_created=boot["movements"],
    )
