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
        project_id = client.get("/api/projects", headers=owner).json()["items"][0]["id"]
        assert client.get(f"/api/projects/{project_id}/topics", headers=owner).json()["total"] == 0
        assert client.post("/api/materials", headers=owner, data={"title": "No topic"}, files={"file": ("notes.txt", b"abc", "text/plain")}).status_code == 422
        topic = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"})
        assert topic.status_code == 201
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


def test_image_material_upload() -> None:
    with TestClient(app) as client:
        owner = headers(client)
        project_id = client.get("/api/projects", headers=owner).json()["items"][0]["id"]
        topic_id = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).json()["id"]
        form = {"title": "Схема", "project_id": project_id, "topic_folder_id": topic_id}
        image = b"\x89PNG\r\n\x1a\n" + b"image bytes"
        uploaded = client.post("/api/materials", headers=owner, data=form, files={"file": ("diagram.png", image, "image/png")})
        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["file_type"] == "png"
        assert client.get(f"/api/materials/{uploaded.json()['id']}/file", headers=owner).content == image
        bad = client.post("/api/materials", headers=owner, data=form, files={"file": ("diagram.png", b"not an image", "image/png")})
        assert bad.status_code == 400
