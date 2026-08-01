from datetime import date, timedelta

from app.core.security import hash_password
from app.models.business import Business
from app.models.product import Product
from app.models.user import User


def _auth_headers(client) -> dict[str, str]:
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.com", "password": "password123"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['token']}"}


def test_create_product_and_restock_requires_expiry(seeded_client):
    headers = _auth_headers(seeded_client)
    create = seeded_client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Ben Af Salla",
            "category": "Mish",
            "stock": 10,
            "purchasePrice": 2.5,
            "sellingPrice": 3.2,
            "unit": "copë",
            "expiresAt": (date.today() + timedelta(days=20)).isoformat(),
        },
    )
    assert create.status_code == 201
    product = create.json()
    assert product["name"] == "Ben Af Salla"
    assert product["stock"] == 10
    assert product["expiresAt"]

    bad = seeded_client.post(
        f"/api/v1/products/{product['id']}/restock",
        headers=headers,
        json={"quantity": 5},
    )
    assert bad.status_code == 422

    ok = seeded_client.post(
        f"/api/v1/products/{product['id']}/restock",
        headers=headers,
        json={
            "quantity": 5,
            "expiresAt": (date.today() + timedelta(days=40)).isoformat(),
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["stock"] == 15
    assert body["expiresAt"] == (date.today() + timedelta(days=40)).isoformat()


def test_create_update_delete_supplier(seeded_client):
    headers = _auth_headers(seeded_client)
    create = seeded_client.post(
        "/api/v1/suppliers",
        headers=headers,
        json={
            "name": "Devolli",
            "contact": "Agim",
            "email": "agim@devolli.test",
            "phone": "+383 44 111 000",
            "category": "Dairy",
        },
    )
    assert create.status_code == 201
    supplier = create.json()
    assert supplier["name"] == "Devolli"

    patch = seeded_client.patch(
        f"/api/v1/suppliers/{supplier['id']}",
        headers=headers,
        json={"phone": "+383 44 222 000"},
    )
    assert patch.status_code == 200
    assert patch.json()["phone"] == "+383 44 222 000"

    delete = seeded_client.delete(
        f"/api/v1/suppliers/{supplier['id']}",
        headers=headers,
    )
    assert delete.status_code == 204


def test_confirm_existing_product_requires_expiry(seeded_client, db_session):
    headers = _auth_headers(seeded_client)
    from app.core.ids import generate_id, utcnow
    from app.models.invoice import Invoice, InvoiceItem

    product = Product(
        id=generate_id("prd"),
        business_id="biz_test",
        name="Milk 1L",
        category="Dairy",
        stock=5,
        purchase_price=1.0,
        selling_price=1.4,
        created_at=utcnow(),
    )
    invoice = Invoice(
        id="INV-TEST-1",
        business_id="biz_test",
        supplier="Devolli",
        date=date.today(),
        total=10.0,
        status="processed",
        created_at=utcnow(),
    )
    item = InvoiceItem(
        invoice_id="INV-TEST-1",
        name="Milk 1L",
        quantity=10,
        price=1.0,
    )
    db_session.add_all([product, invoice, item])
    db_session.commit()

    missing = seeded_client.post(
        "/api/v1/invoices/INV-TEST-1/confirm",
        headers=headers,
        json={"invoiceId": "INV-TEST-1", "lines": [{"name": "Milk 1L"}]},
    )
    assert missing.status_code == 422

    ok = seeded_client.post(
        "/api/v1/invoices/INV-TEST-1/confirm",
        headers=headers,
        json={
            "invoiceId": "INV-TEST-1",
            "lines": [
                {
                    "name": "Milk 1L",
                    "expiresAt": (date.today() + timedelta(days=14)).isoformat(),
                }
            ],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True
