def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_register_login_me_camelcase(client):
    payload = {
        "businessName": "New Co",
        "ownerName": "Filan Fisteku",
        "email": "filan@newco-ks.com",
        "phone": "+383 44 111 222",
        "password": "password123",
        "category": "Other",
    }
    reg = client.post("/api/v1/auth/register", json=payload)
    assert reg.status_code == 200
    body = reg.json()
    assert "token" in body
    assert body["user"]["email"] == "filan@newco-ks.com"
    assert body["user"]["businessId"]
    assert body["business"]["name"] == "New Co"
    assert "createdAt" in body["business"]
    assert "expiresAt" in body

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "filan@newco-ks.com", "password": "password123"},
    )
    assert login.status_code == 200
    token = login.json()["token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "filan@newco-ks.com"


def test_protected_route_requires_auth(client):
    res = client.get("/api/v1/products")
    assert res.status_code == 401


def test_login_invalid(seeded_client):
    res = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.com", "password": "wrong"},
    )
    assert res.status_code == 401
