from unittest.mock import MagicMock, patch

from sqlalchemy import select

from app.core.ids import utcnow
from app.schemas.settings import ConnectionTestResponse
from app.services import db_connection_service as svc


def test_probe_missing_fields():
    result = svc.probe_sql_connection("PostgreSQL", "", 5432, "", "", "")
    assert result.status == "Not Connected"
    assert "required" in result.message.lower()


def test_probe_other_type_rejected():
    result = svc.probe_sql_connection("Other", "localhost", 5432, "db", "u", "p")
    assert result.status == "Not Connected"
    assert "PostgreSQL and MySQL" in result.message


def test_probe_success_mocked():
    mock_conn = MagicMock()
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = mock_conn
    mock_engine.connect.return_value.__exit__.return_value = False

    with patch(
        "app.services.db_connection_service.create_engine", return_value=mock_engine
    ):
        result = svc.probe_sql_connection(
            "PostgreSQL", "localhost", 5432, "faturify", "faturify", "faturify"
        )

    assert result.status == "Connected"
    assert "localhost:5432/faturify" in result.message
    mock_engine.dispose.assert_called_once()


def test_probe_failure_mocked():
    mock_engine = MagicMock()
    mock_engine.connect.side_effect = RuntimeError("connection refused")

    with patch(
        "app.services.db_connection_service.create_engine", return_value=mock_engine
    ):
        result = svc.probe_sql_connection(
            "PostgreSQL", "bad.host", 5432, "db", "u", "secret"
        )

    assert result.status == "Not Connected"
    assert "connection refused" in result.message.lower()


def test_host_port_parsing():
    host, port = svc._parse_host_port("db.example.com:6543", None, "PostgreSQL")
    assert host == "db.example.com"
    assert port == 6543

    host2, port2 = svc._parse_host_port("db.example.com", 3306, "MySQL")
    assert host2 == "db.example.com"
    assert port2 == 3306


def test_settings_database_flow(seeded_client):
    login = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.com", "password": "password123", "rememberMe": True},
    )
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    empty = seeded_client.get("/api/v1/settings/database", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["status"] == "Not Connected"

    payload = {
        "databaseType": "PostgreSQL",
        "host": "localhost",
        "port": 5432,
        "databaseName": "faturify",
        "username": "faturify",
        "password": "faturify",
        "apiKey": "erp-key-1",
        "status": "Not Connected",
        "syncProducts": False,
    }

    fake = ConnectionTestResponse(
        status="Connected",
        message="Connected to PostgreSQL at localhost:5432/faturify",
        last_tested_at=utcnow(),
    )
    with patch(
        "app.services.db_connection_service.probe_sql_connection", return_value=fake
    ):
        tested = seeded_client.post(
            "/api/v1/settings/database/test", headers=headers, json=payload
        )
    assert tested.status_code == 200
    body = tested.json()
    assert body["status"] == "Connected"

    saved = seeded_client.get("/api/v1/settings/database", headers=headers)
    assert saved.status_code == 200
    data = saved.json()
    assert data["status"] == "Connected"
    assert data["host"] == "localhost"
    assert data["port"] == 5432
    assert data["password"] == "••••••••••••"
    assert data["apiKey"] == "••••••••••••"

    # Saving with masked secrets keeps stored values
    update = {
        **payload,
        "password": "••••••••••••",
        "apiKey": "••••••••••••",
        "status": "Connected",
    }
    put = seeded_client.put("/api/v1/settings/database", headers=headers, json=update)
    assert put.status_code == 200
    assert put.json()["status"] == "Connected"


def test_sync_is_per_business(db_session):
    """Two businesses can import the same ERP catalog without ID collisions."""
    from app.models import Business, DatabaseConnection, Product, User
    from app.core.security import hash_password

    for biz_id, email in [("biz_a", "a@test.com"), ("biz_b", "b@test.com")]:
        db_session.add(
            Business(
                id=biz_id,
                name=biz_id,
                owner="Owner",
                email=email,
                category="Other",
            )
        )
        db_session.add(
            User(
                id=f"usr_{biz_id}",
                name="Owner",
                email=email,
                password_hash=hash_password("password123"),
                business_id=biz_id,
            )
        )
        db_session.add(
            DatabaseConnection(
                id=f"dbc_{biz_id}",
                business_id=biz_id,
                database_type="PostgreSQL",
                host="localhost",
                port=5432,
                database_name="erp_demo",
                username="erp_user",
                password="erp_pass",
                api_key="",
                status="Connected",
            )
        )
    db_session.commit()

    fake_rows = [
        {
            "id": 1,
            "name": "Fresh Milk 1L",
            "category": "Dairy",
            "stock": 10,
            "purchase_price": 1.0,
            "selling_price": 1.5,
            "unit": "bottle",
        }
    ]

    with patch(
        "app.services.db_connection_service.fetch_external_products",
        return_value=fake_rows,
    ):
        r1 = svc.sync_products_from_external_db(db_session, "biz_a")
        r2 = svc.sync_products_from_external_db(db_session, "biz_b")

    assert r1.total == 1 and r2.total == 1
    products = db_session.scalars(select(Product)).all()
    ids = {p.id for p in products}
    assert "erp_biz_a_1" in ids
    assert "erp_biz_b_1" in ids
    assert len(products) == 2

