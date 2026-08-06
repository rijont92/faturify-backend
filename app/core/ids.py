import secrets
import string
from datetime import date, datetime, timezone
from typing import Optional


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today_iso() -> str:
    return date.today().isoformat()


def generate_id(prefix: str, length: int = 8) -> str:
    alphabet = string.ascii_lowercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix}_{suffix}"


def generate_invoice_id(prefix: str = "INV") -> str:
    year = date.today().year
    suffix = "".join(secrets.choice(string.digits) for _ in range(4))
    return f"{prefix}-{year}-{suffix}"


def generate_scan_invoice_id() -> str:
    suffix = "".join(secrets.choice(string.digits) for _ in range(4))
    return f"INV-SCAN-{suffix}"


def derive_product_status(
    stock: int,
    *,
    low_threshold: int = 50,
) -> str:
    if stock <= 0:
        return "out_of_stock"
    if stock <= low_threshold:
        return "low_stock"
    return "in_stock"
