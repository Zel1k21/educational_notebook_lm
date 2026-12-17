from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def auth_headers(client: TestClient) -> dict[str, str]:
    email = f"artifact-{uuid4()}@example.com"
    created = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"})
    assert created.status_code == 201, created.text
    logged_in = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert logged_in.status_code == 200, logged_in.text
    return {"Authorization": f"Bearer {logged_in.json()['access_token']}"}


def test_artifact_lifecycle_and_ownership() -> None:
    original = {"questions": [{"question": "2 + 2?", "options": ["3", "4"], "correct_index": 1}]}
    changed = {"questions": [{"question": "3 + 3?", "options": ["5", "6"], "correct_index": 1}]}
    with TestClient(app) as client:
        owner = auth_headers(client)
        stranger = auth_headers(client)
        project_id = client.get("/api/projects", headers=owner).json()["items"][0]["id"]
        assert client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).status_code == 201
        assert client.get("/api/templates", headers=owner).status_code == 200
        assert client.get("/api/templates").status_code == 401

        invalid = client.post("/api/artifacts", headers=owner, json={"title": "Quiz", "type": "quiz", "content": {"questions": []}})
        assert invalid.status_code == 422
        invalid_index = client.post("/api/artifacts", headers=owner, json={"title": "Quiz", "type": "quiz", "content": {"questions": [{"question": "Q", "options": ["A", "B"], "correct_index": 2}]}})
        assert invalid_index.status_code == 422

        created = client.post("/api/artifacts", headers=owner, json={"title": "Quiz", "type": "quiz", "content": original})
        assert created.status_code == 201, created.text
        artifact_id = created.json()["id"]
        assert created.json()["revision"] == 1

        assert client.get(f"/api/artifacts/{artifact_id}", headers=stranger).status_code == 404
        assert client.put(f"/api/artifacts/{artifact_id}", headers=stranger, json={"revision": 1, "title": "Stolen", "content": changed}).status_code == 404
        assert client.get(f"/api/artifacts/{artifact_id}/versions", headers=stranger).status_code == 404
        assert client.delete(f"/api/artifacts/{artifact_id}", headers=stranger).status_code == 404
        assert client.get("/api/artifacts", headers=stranger).json()["total"] == 0

        updated = client.put(f"/api/artifacts/{artifact_id}", headers=owner, json={"revision": 1, "title": "Quiz edited", "content": changed})
        assert updated.status_code == 200, updated.text
        assert updated.json()["revision"] == 2
        assert updated.json()["is_edited"] is True
        assert updated.json()["content"] == changed
        assert client.put(f"/api/artifacts/{artifact_id}", headers=owner, json={"revision": 1, "title": "Stale", "content": original}).status_code == 409

        versions = client.get(f"/api/artifacts/{artifact_id}/versions", headers=owner)
        assert versions.status_code == 200
        assert versions.json()["total"] == 1
        assert versions.json()["items"][0]["version_number"] == 1
        assert versions.json()["items"][0]["content"] == original

        restored = client.post(f"/api/artifacts/{artifact_id}/restore", headers=owner, json={"revision": 2, "version_number": 1})
        assert restored.status_code == 200, restored.text
        assert restored.json()["revision"] == 3
        assert restored.json()["content"] == original
        assert client.get(f"/api/artifacts/{artifact_id}/versions", headers=owner).json()["total"] == 2
        assert client.get("/api/artifacts?limit=1&offset=0", headers=owner).json()["total"] == 1

        barrier = Barrier(2)

        def concurrent_update() -> int:
            barrier.wait()
            response = client.put(f"/api/artifacts/{artifact_id}", headers=owner, json={"revision": 3, "title": "Concurrent edit", "content": changed})
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(lambda _: concurrent_update(), range(2)))
        assert statuses == [200, 409]
        assert client.get(f"/api/artifacts/{artifact_id}/versions", headers=owner).json()["total"] == 3

        assert client.delete(f"/api/artifacts/{artifact_id}", headers=owner).status_code == 204
        assert client.get(f"/api/artifacts/{artifact_id}", headers=owner).status_code == 404
