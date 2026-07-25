"""Build realistic supplier profiles from invoice supplier names."""

from __future__ import annotations

import hashlib
import re

# Contact person + category defaults for known market suppliers
SUPPLIER_PROFILES: dict[str, dict[str, str]] = {
    "Dairy & Co Supply": {
        "contact": "Arta Krasniqi",
        "email": "arta.krasniqi@dairyco-ks.com",
        "phone": "+383 44 120 450",
        "category": "Dairy",
    },
    "EuroFood Distributors": {
        "contact": "Besnik Gashi",
        "email": "orders@eurofood-ks.com",
        "phone": "+383 44 231 780",
        "category": "Grocery Wholesale",
    },
    "FreshFarm Kosovo": {
        "contact": "Liridona Berisha",
        "email": "sales@freshfarm-ks.com",
        "phone": "+383 45 312 690",
        "category": "Produce",
    },
    "MarketLink Imports": {
        "contact": "Driton Hoxha",
        "email": "import@marketlink-ks.com",
        "phone": "+383 44 508 220",
        "category": "Imports",
    },
    "Prishtina Wholesale": {
        "contact": "Valon Mustafa",
        "email": "contact@prishtinawholesale.com",
        "phone": "+383 38 245 110",
        "category": "Wholesale",
    },
}


def _stable_int(seed: str, modulo: int) -> int:
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return int(digest[:8], 16) % max(modulo, 1)


def _slug_email_domain(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())[:18] or "supplier"
    return f"{slug}-ks.com"


def build_supplier_profile(name: str, order_count: int = 1) -> dict:
    """Return contact/email/phone/category/orders/reliability for a supplier name."""
    profile = SUPPLIER_PROFILES.get(name)
    if profile:
        contact = profile["contact"]
        email = profile["email"]
        phone = profile["phone"]
        category = profile["category"]
    else:
        # Generate stable realistic fields for unknown suppliers
        first_names = ["Arben", "Blerta", "Dardan", "Elira", "Fitore", "Gzim", "Hana"]
        last_names = ["Krasniqi", "Gashi", "Berisha", "Hoxha", "Mustafa", "Shala"]
        contact = (
            f"{first_names[_stable_int(name, len(first_names))]} "
            f"{last_names[_stable_int(name + 'ln', len(last_names))]}"
        )
        local = contact.lower().replace(" ", ".")
        email = f"{local}@{_slug_email_domain(name)}"
        phone = (
            f"+383 4{_stable_int(name, 5) + 4} "
            f"{_stable_int(name + 'a', 900) + 100:03d} "
            f"{_stable_int(name + 'b', 900):03d}"
        )
        category = "Wholesale"

    reliability = 88.0 + _stable_int(name + "rel", 11)  # 88–98
    return {
        "name": name,
        "contact": contact,
        "email": email,
        "phone": phone,
        "category": category,
        "total_orders": max(order_count, 1),
        "reliability": float(reliability),
    }
