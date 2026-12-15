from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.main import app


def headers(client: TestClient) -> dict[str, str]:
    email = f"material-{uuid4()}@example.com"
    assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
    response = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_material_upload_and_ownership() -> None:
    with TestClient(app) as client:
        owner = headers(client)
        stranger = headers(client)
        invalid = client.post("/api/materials", headers=owner, data={"title": "Bad"}, files={"file": ("bad.txt", b"abc", "application/pdf")})
        assert invalid.status_code == 400

        uploaded = client.post("/api/materials", headers=owner, data={"title": "Notes"}, files={"file": ("notes.txt", b"Lesson notes", "text/plain")})
        assert uploaded.status_code == 201, uploaded.text
        material_id = uploaded.json()["id"]
        assert uploaded.json()["file_size"] == 12
        assert uploaded.json()["original_filename"] == "notes.txt"

        assert client.get("/api/materials", headers=owner).json()["total"] == 1
        assert client.get("/api/materials?limit=1&offset=0", headers=owner).status_code == 200
        assert client.get(f"/api/materials/{material_id}", headers=owner).status_code == 200
        assert client.get(f"/api/materials/{material_id}", headers=stranger).status_code == 404
        assert client.get(f"/api/materials/{material_id}/download", headers=stranger).status_code == 404
        assert client.get(f"/api/materials/{material_id}/file", headers=stranger).status_code == 404
        assert client.delete(f"/api/materials/{material_id}", headers=stranger).status_code == 404

        download = client.get(f"/api/materials/{material_id}/download", headers=owner)
        assert download.status_code == 200
        assert download.json()["expires_in"] == 900
        assert download.json()["url"].startswith("http://localhost:9000/source-materials/")
        fetched = httpx.get(download.json()["url"].replace("localhost:9000", "host.docker.internal:9000"), headers={"Host": "localhost:9000"})
        assert fetched.status_code == 200, fetched.text
        assert fetched.content == b"Lesson notes"
        inline = client.get(f"/api/materials/{material_id}/file", headers=owner)
        assert inline.status_code == 200
        assert inline.content == b"Lesson notes"
        assert inline.headers["content-type"].startswith("text/plain")
        assert client.delete(f"/api/materials/{material_id}", headers=owner).status_code == 204
        assert client.get(f"/api/materials/{material_id}", headers=owner).status_code == 404
