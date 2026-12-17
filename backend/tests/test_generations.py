import asyncio
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.tasks.generation import process_generation


def headers(client: TestClient) -> dict[str, str]:
    email = f"generation-{uuid4()}@example.com"
    assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_generation_job_lifecycle(monkeypatch) -> None:
    monkeypatch.setattr("app.api.generations.run_generation.apply_async", lambda **kwargs: None)
    with TestClient(app) as client:
        owner = headers(client)
        stranger = headers(client)
        project_id = client.get("/api/projects", headers=owner).json()["items"][0]["id"]
        assert client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).status_code == 201
        stranger_project_id = client.get("/api/projects", headers=stranger).json()["items"][0]["id"]
        assert client.post(f"/api/projects/{stranger_project_id}/topics", headers=stranger, json={"name": "Тема"}).status_code == 201
        uploaded = client.post("/api/materials", headers=owner, data={"title": "Algebra"}, files={"file": ("notes.txt", b"Algebra notes", "text/plain")})
        assert uploaded.status_code == 201, uploaded.text
        source_id = uploaded.json()["id"]

        foreign = client.post("/api/generations", headers=stranger, json={"type": "quiz", "source_material_ids": [source_id]})
        assert foreign.status_code == 404
        duplicate = client.post("/api/generations", headers=owner, json={"type": "quiz", "source_material_ids": [source_id, source_id]})
        assert duplicate.status_code == 422

        created = client.post("/api/generations", headers=owner, json={"type": "quiz", "source_material_ids": [source_id], "parameters": {"difficulty": "easy"}})
        assert created.status_code == 201, created.text
        job_id = created.json()["id"]
        assert created.json()["status"] == "queued"
        assert created.json()["source_material_ids"] == [source_id]
        assert client.get(f"/api/generations/{job_id}", headers=stranger).status_code == 404
        assert client.get("/api/generations", headers=stranger).json()["total"] == 0
        assert client.delete(f"/api/materials/{source_id}", headers=owner).status_code == 409

        asyncio.run(process_generation(UUID(job_id)))
        completed = client.get(f"/api/generations/{job_id}", headers=owner)
        assert completed.status_code == 200
        assert completed.json()["status"] == "completed"
        artifact_id = completed.json()["artifact_id"]
        assert artifact_id is not None
        artifact = client.get(f"/api/artifacts/{artifact_id}", headers=owner)
        assert artifact.status_code == 200
        assert artifact.json()["type"] == "quiz"

        asyncio.run(process_generation(UUID(job_id)))
        again = client.get(f"/api/generations/{job_id}", headers=owner)
        assert again.json()["artifact_id"] == artifact_id
        assert client.get("/api/artifacts", headers=owner).json()["total"] == 1

        class FailingProvider:
            async def generate(self, artifact_type, source_titles, parameters):
                raise RuntimeError("Private failure detail")

        monkeypatch.setattr("app.tasks.generation.provider", FailingProvider())
        failed_job = client.post("/api/generations", headers=owner, json={"type": "presentation", "source_material_ids": [source_id]})
        assert failed_job.status_code == 201
        failed_id = failed_job.json()["id"]
        asyncio.run(process_generation(UUID(failed_id)))
        failure = client.get(f"/api/generations/{failed_id}", headers=owner).json()
        assert failure["status"] == "failed"
        assert "Private failure detail" not in failure["error_message"]
