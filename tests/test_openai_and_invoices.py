from io import BytesIO
from unittest.mock import MagicMock

import pytest

from app.services.openai_service import (
    ExtractedInvoiceDTO,
    OpenAIService,
    mock_extract_invoice,
)


def test_mock_extract_shape():
    result = mock_extract_invoice()
    assert result.supplier == "ABC Material"
    assert len(result.products) == 3
    assert result.total == 462.0
    assert result.status == "pending"


@pytest.mark.asyncio
async def test_openai_disabled_uses_mock():
    settings = MagicMock()
    settings.OPENAI_API_KEY = ""
    settings.USE_MOCK_AI = True
    settings.openai_enabled = False
    settings.OPENAI_VISION_MODEL = "gpt-4o-mini"

    svc = OpenAIService(settings)
    assert svc.enabled is False
    result = await svc.extract_invoice(b"fake", "x.png", "image/png")
    assert isinstance(result, ExtractedInvoiceDTO)
    assert result.total == 462.0


@pytest.mark.asyncio
async def test_openai_parse_failure_falls_back():
    settings_obj = MagicMock()
    settings_obj.OPENAI_API_KEY = "sk-test"
    settings_obj.USE_MOCK_AI = False
    settings_obj.openai_enabled = True
    settings_obj.OPENAI_VISION_MODEL = "gpt-4o-mini"
    settings_obj.OPENAI_MODEL = "gpt-4o-mini"

    client = MagicMock()
    client.chat.completions.create.side_effect = RuntimeError("boom")

    svc = OpenAIService(settings_obj)
    svc.enabled = True
    svc.client = client
    result = await svc.extract_invoice(b"img", "inv.png", "image/png")
    assert result.supplier == "ABC Material"


def test_invoice_upload_mock(seeded_client):
    login = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.com", "password": "password123"},
    )
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    files = {"file": ("invoice.png", BytesIO(b"fakepng"), "image/png")}
    res = seeded_client.post("/api/v1/invoices/upload", headers=headers, files=files)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "pending"
    assert body["supplier"] == "ABC Material"
    assert len(body["products"]) == 3
    assert "confidence" in body["products"][0]

    confirm = seeded_client.post(
        f"/api/v1/invoices/{body['id']}/confirm",
        headers=headers,
        json={"invoiceId": body["id"]},
    )
    assert confirm.status_code == 200
    assert confirm.json() == {"ok": True}

    products = seeded_client.get("/api/v1/products", headers=headers)
    assert products.status_code == 200
    names = {p["name"] for p in products.json()}
    assert "Cement 25kg" in names
