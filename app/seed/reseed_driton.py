"""Reseed biz_003 (Driton / Tregu Marketi) with rich, realistic demo data.

- Keeps the business/user rows intact.
- Wipes and rebuilds: products, invoices, stock movements, insights, suppliers.
- Generates this-week invoices so Sales Trend chart is populated.
- Generates stock movements for all 7 days this week.
- No expiry insights.

Usage:
    python -m app.seed.reseed_driton
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, select

from app.core.ids import generate_id, utcnow
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.models import (
    AIInsight,
    Invoice,
    InvoiceItem,
    Product,
    StockMovement,
    Supplier,
)

BIZ = "biz_003"
TODAY = date.today()
WEEK_START = TODAY - timedelta(days=TODAY.weekday())  # Monday of this week


# ─── Kosovo grocery products ─────────────────────────────────────────────────

PRODUCTS = [
    # Snacks
    {"id": "p03_01", "name": "Vipa Çips Paprika 150g",        "category": "Snacks",    "stock": 136, "pp": 0.55, "sp": 0.89, "unit": "copë"},
    {"id": "p03_02", "name": "Vipa Çips Kripë & Uthull 150g", "category": "Snacks",    "stock": 98,  "pp": 0.55, "sp": 0.89, "unit": "copë"},
    {"id": "p03_03", "name": "Vipa Corn Snack 80g",            "category": "Snacks",    "stock": 74,  "pp": 0.35, "sp": 0.55, "unit": "copë"},
    {"id": "p03_04", "name": "Eurocrem Çokollatë 100g",        "category": "Ëmbëlsira", "stock": 88,  "pp": 0.70, "sp": 1.10, "unit": "copë"},
    {"id": "p03_05", "name": "Najada Biskota 200g",             "category": "Ëmbëlsira", "stock": 55,  "pp": 0.65, "sp": 0.99, "unit": "copë"},
    # Drinks
    {"id": "p03_06", "name": "Birra Peja 0.5L",                "category": "Pije",      "stock": 168, "pp": 0.55, "sp": 0.90, "unit": "shishe"},
    {"id": "p03_07", "name": "Birra Peja 2L",                  "category": "Pije",      "stock": 52,  "pp": 1.80, "sp": 2.60, "unit": "shishe"},
    {"id": "p03_08", "name": "Rugove Ujë Natyral 1.5L",        "category": "Pije",      "stock": 210, "pp": 0.28, "sp": 0.50, "unit": "shishe"},
    {"id": "p03_09", "name": "Rugove Ujë Natyral 0.5L",        "category": "Pije",      "stock": 188, "pp": 0.18, "sp": 0.35, "unit": "shishe"},
    {"id": "p03_10", "name": "Coca-Cola 1.5L",                 "category": "Pije",      "stock": 104, "pp": 0.75, "sp": 1.20, "unit": "shishe"},
    {"id": "p03_11", "name": "Fanta Portokalli 1.5L",          "category": "Pije",      "stock": 80,  "pp": 0.72, "sp": 1.15, "unit": "shishe"},
    {"id": "p03_12", "name": "Sprite 1.5L",                    "category": "Pije",      "stock": 66,  "pp": 0.72, "sp": 1.15, "unit": "shishe"},
    {"id": "p03_13", "name": "Frutomania Lëng Mollë 1L",       "category": "Pije",      "stock": 58,  "pp": 0.85, "sp": 1.30, "unit": "kuti"},
    {"id": "p03_14", "name": "Frutomania Lëng Portokalli 1L",  "category": "Pije",      "stock": 48,  "pp": 0.85, "sp": 1.30, "unit": "kuti"},
    # Dairy
    {"id": "p03_15", "name": "Bylmet Qumësht i Freskët 1L",    "category": "Bulmet",    "stock": 92,  "pp": 0.95, "sp": 1.35, "unit": "kuti"},
    {"id": "p03_16", "name": "Bylmet Jogurt Natyral 500g",      "category": "Bulmet",    "stock": 70,  "pp": 0.70, "sp": 1.05, "unit": "kuti"},
    {"id": "p03_17", "name": "Bylmet Gjalpë 250g",              "category": "Bulmet",    "stock": 38,  "pp": 1.80, "sp": 2.50, "unit": "copë"},
    {"id": "p03_18", "name": "Bylmet Djathë i Bardhë 500g",     "category": "Bulmet",    "stock": 30,  "pp": 2.40, "sp": 3.40, "unit": "copë"},
    # Grains / staples
    {"id": "p03_19", "name": "KABI Miell i Bardhë 1kg",        "category": "Drithëra",  "stock": 110, "pp": 0.65, "sp": 0.95, "unit": "qese"},
    {"id": "p03_20", "name": "KABI Miell Tip 400 1kg",         "category": "Drithëra",  "stock": 85,  "pp": 0.70, "sp": 1.00, "unit": "qese"},
    {"id": "p03_21", "name": "Oriz i Gjërë 1kg",               "category": "Drithëra",  "stock": 72,  "pp": 1.10, "sp": 1.60, "unit": "qese"},
    {"id": "p03_22", "name": "Makarona Spaghetti 500g",        "category": "Drithëra",  "stock": 88,  "pp": 0.55, "sp": 0.85, "unit": "copë"},
    {"id": "p03_23", "name": "Sheqer i Bardhë 1kg",            "category": "Bazë",      "stock": 95,  "pp": 0.85, "sp": 1.20, "unit": "qese"},
    {"id": "p03_24", "name": "Kripë e Gurit 1kg",              "category": "Bazë",      "stock": 62,  "pp": 0.30, "sp": 0.50, "unit": "qese"},
    {"id": "p03_25", "name": "Vaj Luledielli 1L",              "category": "Bazë",      "stock": 46,  "pp": 1.60, "sp": 2.30, "unit": "shishe"},
    # Meat / cold cuts
    {"id": "p03_26", "name": "Ben Af Salla Pule 300g",         "category": "Mish",      "stock": 44,  "pp": 1.90, "sp": 2.80, "unit": "copë"},
    {"id": "p03_27", "name": "Ben Af Suxhuk Viçi 300g",       "category": "Mish",      "stock": 34,  "pp": 2.20, "sp": 3.20, "unit": "copë"},
    {"id": "p03_28", "name": "Fileto Pule 1kg",                "category": "Mish",      "stock": 22,  "pp": 4.50, "sp": 6.20, "unit": "kg"},
    # Produce
    {"id": "p03_29", "name": "Domate 1kg",                     "category": "Perime",    "stock": 38,  "pp": 0.80, "sp": 1.40, "unit": "kg"},
    {"id": "p03_30", "name": "Patate 1kg",                     "category": "Perime",    "stock": 82,  "pp": 0.35, "sp": 0.65, "unit": "kg"},
    {"id": "p03_31", "name": "Mollë 1kg",                      "category": "Fruta",     "stock": 54,  "pp": 0.70, "sp": 1.20, "unit": "kg"},
    {"id": "p03_32", "name": "Banane 1kg",                     "category": "Fruta",     "stock": 48,  "pp": 0.90, "sp": 1.50, "unit": "kg"},
    # Hygiene
    {"id": "p03_33", "name": "Detergjent Rrobe 2L",            "category": "Higjienë",  "stock": 40,  "pp": 2.80, "sp": 4.20, "unit": "shishe"},
    {"id": "p03_34", "name": "Sapun Enësh 500ml",              "category": "Higjienë",  "stock": 58,  "pp": 0.90, "sp": 1.40, "unit": "shishe"},
    {"id": "p03_35", "name": "Letër Higjienike 8 Rula",        "category": "Higjienë",  "stock": 46,  "pp": 1.50, "sp": 2.40, "unit": "paketë"},
]

SUPPLIERS = [
    {"name": "Vipa Sh.p.k.",              "contact": "Agron Kelmendi",  "email": "sales@vipa-ks.com",               "phone": "+383 38 551 200", "cat": "Snacks"},
    {"name": "Devolli Corporation",       "contact": "Arben Devolli",   "email": "orders@devolli-corporation.com",  "phone": "+383 38 600 600", "cat": "Ushqim"},
    {"name": "Birra Peja Sh.a.",          "contact": "Fitim Berisha",   "email": "shitje@birrapeja.com",            "phone": "+383 39 421 222", "cat": "Pije"},
    {"name": "Rugove Sh.p.k.",            "contact": "Liridon Krasniqi","email": "info@rugove.eu",                  "phone": "+383 38 245 800", "cat": "Ujë"},
    {"name": "Coca-Cola HBC Kosovo",      "contact": "Drita Gashi",     "email": "kosovo.orders@cchellenic.com",    "phone": "+383 38 566 100", "cat": "Pije"},
    {"name": "Bylmet Sh.a.",              "contact": "Arta Hoxha",      "email": "shitje@bylmet.com",               "phone": "+383 38 512 400", "cat": "Bulmet"},
    {"name": "KABI Sh.p.k.",              "contact": "Besnik Shala",    "email": "info@kabi-ks.com",                "phone": "+383 38 548 300", "cat": "Drithëra"},
    {"name": "Ben Af Sh.p.k.",            "contact": "Valon Morina",    "email": "furnizim@benaf-ks.com",           "phone": "+383 44 220 110", "cat": "Mish"},
    {"name": "Elkos Group",               "contact": "Dardan Berisha",  "email": "wholesale@elkosgroup.com",        "phone": "+383 38 600 100", "cat": "Shumicë"},
    {"name": "Tregu Furnizimi Sh.p.k.",   "contact": "Besnik Morina",   "email": "besnik@tregufurnizimi.com",       "phone": "+383 44 777 000", "cat": "Ushqim"},
]

# Invoice definitions for this week (Mon–Fri only — Sat & Sun are free days)
WEEK_INVOICES = [
    # offset_from_monday, supplier, product_ids, qty_each, status
    (0, "Rugove Sh.p.k.",          ["p03_08", "p03_09"],              [120, 90], "confirmed"),
    (0, "Bylmet Sh.a.",            ["p03_15", "p03_16", "p03_17"],   [60, 40, 20], "confirmed"),
    (1, "Birra Peja Sh.a.",        ["p03_06", "p03_07"],              [96, 36], "confirmed"),
    (1, "Coca-Cola HBC Kosovo",    ["p03_10", "p03_11", "p03_12"],   [72, 48, 48], "confirmed"),
    (2, "Vipa Sh.p.k.",            ["p03_01", "p03_02", "p03_03"],   [60, 48, 40], "confirmed"),
    (2, "Devolli Corporation",     ["p03_04", "p03_05"],              [50, 40], "confirmed"),
    (2, "KABI Sh.p.k.",            ["p03_19", "p03_20"],             [80, 60], "confirmed"),
    (3, "Elkos Group",             ["p03_21", "p03_22", "p03_23"],   [50, 60, 70], "confirmed"),
    (3, "Ben Af Sh.p.k.",          ["p03_26", "p03_27", "p03_28"],   [30, 24, 18], "confirmed"),
    (4, "Tregu Furnizimi Sh.p.k.", ["p03_29", "p03_30", "p03_31", "p03_32"], [40, 80, 50, 48], "confirmed"),
    (4, "Elkos Group",             ["p03_33", "p03_34", "p03_35"],   [30, 40, 36], "confirmed"),
    # Today's fresh invoices (processed)
    (TODAY.weekday(), "Rugove Sh.p.k.",       ["p03_08", "p03_09"], [80, 60], "processed"),
    (TODAY.weekday(), "Vipa Sh.p.k.",         ["p03_01", "p03_02"], [48, 36], "processed"),
    (TODAY.weekday(), "Coca-Cola HBC Kosovo", ["p03_10"],           [60],     "processed"),
]

# Historical invoices for the past 8 months (for revenue chart Jan–Aug)
HISTORICAL_BATCHES = [
    # (days_ago, supplier, total_approx)
    # --- This week / recent (Jun–Aug) ---
    (3,  "Rugove Sh.p.k.",          340.0),
    (5,  "Birra Peja Sh.a.",        280.0),
    (7,  "Bylmet Sh.a.",            420.0),
    (10, "Elkos Group",             510.0),
    (12, "Coca-Cola HBC Kosovo",    390.0),
    (14, "Tregu Furnizimi Sh.p.k.", 320.0),
    (17, "Vipa Sh.p.k.",            260.0),
    (20, "KABI Sh.p.k.",            310.0),
    (23, "Ben Af Sh.p.k.",          480.0),
    (26, "Elkos Group",             560.0),
    # --- May (approx 60–92 days ago) ---
    (30, "Rugove Sh.p.k.",          370.0),
    (35, "Birra Peja Sh.a.",        290.0),
    (40, "Bylmet Sh.a.",            440.0),
    (45, "Elkos Group",             490.0),
    (50, "Coca-Cola HBC Kosovo",    410.0),
    (55, "Tregu Furnizimi Sh.p.k.", 330.0),
    (60, "Vipa Sh.p.k.",            270.0),
    (65, "Elkos Group",             530.0),
    (70, "Ben Af Sh.p.k.",          460.0),
    (75, "KABI Sh.p.k.",            295.0),
    (80, "Rugove Sh.p.k.",          350.0),
    (85, "Birra Peja Sh.a.",        310.0),
    (90, "Bylmet Sh.a.",            380.0),
    # --- April (approx 98–128 days ago) ---
    (98,  "Elkos Group",             475.0),
    (103, "Coca-Cola HBC Kosovo",    360.0),
    (108, "Tregu Furnizimi Sh.p.k.", 298.0),
    (113, "Vipa Sh.p.k.",            245.0),
    (118, "KABI Sh.p.k.",            385.0),
    (123, "Ben Af Sh.p.k.",          440.0),
    (128, "Rugove Sh.p.k.",          320.0),
    # --- March (approx 135–160 days ago) ---
    (135, "Birra Peja Sh.a.",        265.0),
    (139, "Bylmet Sh.a.",            395.0),
    (143, "Elkos Group",             510.0),
    (148, "Coca-Cola HBC Kosovo",    340.0),
    (153, "Tregu Furnizimi Sh.p.k.", 280.0),
    (158, "Vipa Sh.p.k.",            230.0),
    # --- February (approx 165–185 days ago) ---
    (163, "KABI Sh.p.k.",            355.0),
    (167, "Ben Af Sh.p.k.",          415.0),
    (171, "Rugove Sh.p.k.",          295.0),
    (175, "Birra Peja Sh.a.",        245.0),
    (179, "Bylmet Sh.a.",            370.0),
    (183, "Elkos Group",             460.0),
    # --- January (approx 192–215 days ago) ---
    (192, "Coca-Cola HBC Kosovo",    315.0),
    (197, "Tregu Furnizimi Sh.p.k.", 265.0),
    (202, "Vipa Sh.p.k.",            215.0),
    (206, "KABI Sh.p.k.",            340.0),
    (210, "Ben Af Sh.p.k.",          390.0),
    (215, "Rugove Sh.p.k.",          280.0),
]

# Stock movements Mon–Fri only (Sat & Sun are free days)
WEEK_MOVEMENTS = [
    (0, "p03_08", 120, 45),  # Mon - Water in/out
    (0, "p03_06", 80,  35),  # Mon - Beer
    (1, "p03_10", 72,  28),  # Tue - Coca-Cola
    (1, "p03_15", 60,  22),  # Tue - Milk
    (2, "p03_01", 60,  30),  # Wed - Chips
    (2, "p03_19", 80,  40),  # Wed - Flour
    (3, "p03_21", 50,  25),  # Thu - Rice
    (3, "p03_26", 30,  12),  # Thu - Chicken salami
    (4, "p03_29", 40,  20),  # Fri - Tomatoes
    (4, "p03_04", 50,  18),  # Fri - Chocolate
]

INSIGHTS = [
    ("restock",         "Out of Stock Warning: Fileto Pule 1kg",
     "Product: Fileto Pule 1kg\nCurrent stock: 22 kg\nAverage sales: 3.1 kg/day\nForecast: Out of stock in ~7 days\nRecommendation: Order 40 kg this week from Ben Af Sh.p.k.",
     "high"),
    ("stock_prediction","Smart Stock Prediction: Bylmet Gjalpë 250g",
     "Product: Bylmet Gjalpë 250g\nCurrent stock: 38 pcs\nAverage sales: 1.3 pcs/day\nForecast: Out of stock in ~29 days\nRecommendation: Order 20 pcs soon — do not wait for stockout.",
     "medium"),
    ("stock_prediction","Smart Stock Prediction: Detergjent Rrobe 2L",
     "Product: Detergjent Rrobe 2L\nCurrent stock: 40 bottles\nAverage sales: 1.4 bottles/day\nForecast: Out of stock in ~28 days\nRecommendation: Order 25 bottles from Elkos Group.",
     "medium"),
    ("dead_stock",      "Dead Stock Alert: Frutomania Lëng Portokalli 1L",
     "Product: Frutomania Lëng Portokalli 1L\nStock: 48 boxes\nSales in the last 90 days: 6 boxes\nValue tied up: €41\nRecommendation: Create a bundle or discount to move this stock.",
     "medium"),
    ("profit",          "Top Margin: Fileto Pule 1kg",
     "Product: Fileto Pule 1kg\nPurchase: €4.50\nSelling: €6.20\nProfit: €1.70\nMargin: 38%\nRecommendation: Good performer — keep this product well stocked.",
     "medium"),
    ("profit",          "Top Margin: Ben Af Suxhuk Viçi 300g",
     "Product: Ben Af Suxhuk Viçi 300g\nPurchase: €2.20\nSelling: €3.20\nProfit: €1.00\nMargin: 45%\nRecommendation: Strong margin — prioritize this in promotions.",
     "medium"),
    ("sales_forecast",  "Sales Forecast: Rugove Ujë Natyral 1.5L",
     "Product: Rugove Ujë Natyral 1.5L\nSales (previous 30 days): 180 bottles\nSales (last 30 days): 260 bottles\nTrend: +44%\nNext month forecast: ~312 bottles\nSuggestion: Increase stock before August heat — demand is rising.",
     "medium"),
    ("sales_forecast",  "Sales Forecast: Birra Peja 0.5L",
     "Product: Birra Peja 0.5L\nSales (previous 30 days): 140 bottles\nSales (last 30 days): 198 bottles\nTrend: +41%\nNext month forecast: ~238 bottles\nSuggestion: Summer demand is high — stock up from Birra Peja Sh.a.",
     "medium"),
    ("supplier",        "Supplier Intelligence: Elkos Group vs. Tregu Furnizimi",
     "Supplier comparison (average purchase price):\nElkos Group: €0.73 (reliability 94%)\nTregu Furnizimi Sh.p.k.: €0.82 (reliability 91%)\nDifference: +12.3%\nRecommendation: Prefer Elkos Group for dry goods — better price and reliability.",
     "low"),
    ("restock",         "Low Stock: Bylmet Djathë i Bardhë 500g",
     "Product: Bylmet Djathë i Bardhë 500g\nCurrent stock: 30 pcs\nThreshold: 20\nRecommendation: Plan a new order from Bylmet Sh.a. this week.",
     "high"),
]


def reseed() -> None:
    init_db()
    db = SessionLocal()
    product_map = {p["id"]: p for p in PRODUCTS}

    try:
        print(f"Wiping operational data for {BIZ}...")
        db.execute(delete(StockMovement).where(StockMovement.business_id == BIZ))
        db.execute(delete(AIInsight).where(AIInsight.business_id == BIZ))
        db.execute(
            delete(InvoiceItem).where(
                InvoiceItem.invoice_id.in_(
                    select(Invoice.id).where(Invoice.business_id == BIZ)
                )
            )
        )
        db.execute(delete(Invoice).where(Invoice.business_id == BIZ))
        db.execute(delete(Product).where(Product.business_id == BIZ))
        db.execute(delete(Supplier).where(Supplier.business_id == BIZ))
        db.commit()

        # ── Products ─────────────────────────────────────────────────────────
        print("Seeding products...")
        for p in PRODUCTS:
            db.add(Product(
                id=p["id"],
                business_id=BIZ,
                name=p["name"],
                category=p["category"],
                stock=p["stock"],
                purchase_price=p["pp"],
                selling_price=p["sp"],
                unit=p["unit"],
                created_at=utcnow(),
            ))
        db.commit()
        print(f"  {len(PRODUCTS)} products added.")

        # ── Suppliers ────────────────────────────────────────────────────────
        print("Seeding suppliers...")
        sup_ids: dict[str, str] = {}
        for i, s in enumerate(SUPPLIERS):
            sid = generate_id("sup")
            sup_ids[s["name"]] = sid
            db.add(Supplier(
                id=sid,
                business_id=BIZ,
                name=s["name"],
                contact=s["contact"],
                email=s["email"],
                phone=s["phone"],
                category=s["cat"],
                total_orders=12 + i * 4,
                reliability=90.0 + (i % 9),
                created_at=utcnow(),
            ))
        db.commit()
        print(f"  {len(SUPPLIERS)} suppliers added.")

        # ── This-week invoices ───────────────────────────────────────────────
        print("Seeding weekly invoices...")
        week_inv_count = 0
        for offset, sup_name, prod_ids, qtys, status in WEEK_INVOICES:
            inv_date = WEEK_START + timedelta(days=offset)
            if inv_date.weekday() >= 5:  # skip Sat & Sun
                continue
            inv_id = generate_id("INV")
            total = 0.0
            items = []
            for pid, qty in zip(prod_ids, qtys):
                p = product_map[pid]
                price = p["pp"]
                total += qty * price
                items.append(InvoiceItem(
                    name=p["name"],
                    quantity=float(qty),
                    price=price,
                    confidence=96.0,
                ))
            db.add(Invoice(
                id=inv_id,
                business_id=BIZ,
                supplier=sup_name,
                date=inv_date,
                total=round(total, 2),
                status=status,
                created_at=utcnow(),
                items=items,
            ))
            week_inv_count += 1
        db.commit()
        print(f"  {week_inv_count} this-week invoices added.")

        # ── Historical invoices ──────────────────────────────────────────────
        print("Seeding historical invoices...")
        for days_ago, sup_name, total in HISTORICAL_BATCHES:
            inv_date = TODAY - timedelta(days=days_ago)
            inv_id = generate_id("INV")
            # pick a couple of products to list
            prod_sample = PRODUCTS[(days_ago % len(PRODUCTS))]["name"]
            db.add(Invoice(
                id=inv_id,
                business_id=BIZ,
                supplier=sup_name,
                date=inv_date,
                total=total,
                status="confirmed",
                created_at=utcnow(),
                items=[
                    InvoiceItem(
                        name=prod_sample,
                        quantity=float(round(total / PRODUCTS[days_ago % len(PRODUCTS)]["pp"])),
                        price=PRODUCTS[days_ago % len(PRODUCTS)]["pp"],
                        confidence=95.0,
                    )
                ],
            ))
        db.commit()
        print(f"  {len(HISTORICAL_BATCHES)} historical invoices added.")

        # ── Stock movements ──────────────────────────────────────────────────
        print("Seeding stock movements...")
        mov_count = 0
        for offset, pid, in_qty, out_qty in WEEK_MOVEMENTS:
            mov_date = WEEK_START + timedelta(days=offset)
            if mov_date.weekday() >= 5:  # skip Sat & Sun
                continue
            p = product_map[pid]
            db.add(StockMovement(
                business_id=BIZ,
                product_id=pid,
                product_name=p["name"],
                quantity=in_qty,
                date=mov_date,
                type="in",
                created_at=utcnow(),
            ))
            db.add(StockMovement(
                business_id=BIZ,
                product_id=pid,
                product_name=p["name"],
                quantity=out_qty,
                date=mov_date,
                type="out",
                created_at=utcnow(),
            ))
            mov_count += 2
        db.commit()
        print(f"  {mov_count} stock movements added.")

        # ── AI Insights ──────────────────────────────────────────────────────
        print("Seeding insights...")
        for itype, title, desc, priority in INSIGHTS:
            db.add(AIInsight(
                id=generate_id("ins"),
                business_id=BIZ,
                type=itype,
                title=title,
                description=desc,
                priority=priority,
                created_at=utcnow(),
            ))
        db.commit()
        print(f"  {len(INSIGHTS)} insights added.")

        print("\n✅ Reseed complete for driton@tregumarketi.com")
        print(f"   Products: {len(PRODUCTS)} | Suppliers: {len(SUPPLIERS)}")
        print(f"   Invoices: {week_inv_count + len(HISTORICAL_BATCHES)}")
        print(f"   Today's invoices: {sum(1 for o, *_ in WEEK_INVOICES if WEEK_START + timedelta(days=o) == TODAY)}")
        print(f"   Stock movements: {mov_count}")
        print(f"   Insights: {len(INSIGHTS)} (no expiry alerts)")
    finally:
        db.close()


if __name__ == "__main__":
    reseed()
