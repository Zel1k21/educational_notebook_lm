from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def test_registration_login_and_me() -> None:
    email = f"teacher-{uuid4()}@example.com"
    with TestClient(app) as client:
        response = client.post("/api/auth/register", json={"email": email.upper(), "password": "correct-horse-battery", "name": "Teacher"})
        assert response.status_code == 201, response.text
        user = response.json()
        assert user["email"] == email
        assert "password_hash" not in user

        duplicate = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"})
        assert duplicate.status_code == 409

        assert client.get("/api/users/me").status_code == 401
        assert client.get("/api/users/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code == 401

        login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
        assert login.status_code == 200, login.text
        assert login.json()["token_type"] == "bearer"
        token = login.json()["access_token"]
        me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["id"] == user["id"]


def test_registration_validation() -> None:
    with TestClient(app) as client:
        response = client.post("/api/auth/register", json={"email": "invalid", "password": "short"})
        assert response.status_code == 422
