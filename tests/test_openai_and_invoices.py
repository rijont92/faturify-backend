from io import BytesIO
from unittest.mock import MagicMock

import pytest

from app.services.openai_service import (
    InvoiceExtractionResult,
    OpenAIService,
    parse_extraction_payload,
)


def test_parse_extraction_payload():
    parsed = parse_extraction_payload(
        {
            "supplier": "Vipa Sh.p.k.",
            "date": "2026-07-20",
            "products": [
                {"name": "Vipa Çips Paprika 150g", "quantity": 10, "price": 0.55, "confidence": 97}
            ],
            "total": 5.5,
        }
    )
    assert parsed.supplier == "Vipa Sh.p.k."
    assert len(parsed.products) == 1


@pytest.mark.asyncio
async def test_openai_disabled_raises():
    settings = MagicMock()
    settings.OPENAI_API_KEY = ""
    settings.USE_MOCK_AI = True
    settings.openai_enabled = False
    settings.OPENAI_VISION_MODEL = "gpt-4o-mini"

    svc = OpenAIService(settings)
    assert svc.enabled is False
    with pytest.raises(RuntimeError, match="not enabled"):
        await svc.extract_invoice(b"fake", "x.png", "image/png")


@pytest.mark.asyncio
async def test_openai_failure_raises_not_mock():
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
    with pytest.raises(RuntimeError, match="Invoice scan failed"):
        await svc.extract_invoice(b"img", "inv.png", "image/png")


@pytest.mark.asyncio
async def test_openai_success():
    settings_obj = MagicMock()
    settings_obj.OPENAI_API_KEY = "sk-test"
    settings_obj.USE_MOCK_AI = False
    settings_obj.openai_enabled = True
    settings_obj.OPENAI_VISION_MODEL = "gpt-4o-mini"
    settings_obj.OPENAI_MODEL = "gpt-4o-mini"

    payload = {
        "supplier": "Vipa Sh.p.k.",
        "date": "2026-07-20",
        "products": [
            {"name": "Vipa Çips Paprika 150g", "quantity": 10, "price": 0.55, "confidence": 97}
        ],
        "total": 5.5,
        "status": "processed",
    }
    choice = MagicMock()
    choice.message.content = __import__("json").dumps(payload)
    response = MagicMock()
    response.choices = [choice]

    client = MagicMock()
    client.chat.completions.create.return_value = response

    svc = OpenAIService(settings_obj)
    svc.enabled = True
    svc.client = client
    result = await svc.extract_invoice(b"img", "inv.png", "image/png")
    assert isinstance(result, InvoiceExtractionResult)
    assert result.source == "openai"
    assert result.invoice.supplier == "Vipa Sh.p.k."


def test_invoice_upload_without_openai_returns_error(seeded_client, monkeypatch):
    monkeypatch.setenv("USE_MOCK_AI", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.core.config import get_settings

    get_settings.cache_clear()

    login = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.com", "password": "password123"},
    )
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    files = {"file": ("invoice.png", BytesIO(b"fakepng"), "image/png")}
    res = seeded_client.post("/api/v1/invoices/upload", headers=headers, files=files)
    assert res.status_code == 502
    detail = res.json()["detail"]
    assert "OpenAI" in detail or "not enabled" in detail.lower() or "scan failed" in detail.lower()
    assert "ABC Material" not in detail
    assert "Cement" not in detail
