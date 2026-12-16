import asyncio
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.artifact_validation import validate_content
from app.tasks.generation import process_generation


def test_lesson_plan_and_gap_tasks_generate_and_validate(monkeypatch) -> None:
    monkeypatch.setenv("GENERATION_PROVIDER", "test")
    with TestClient(app) as client:
        email = f"more-types-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        source = client.post("/api/materials", headers=headers, data={"title": "Дроби"}, files={"file": ("fractions.txt", b"One half is 1/2.", "text/plain")})
        assert source.status_code == 201, source.text
        for kind, field in (("lesson_plan", "stages"), ("fill_in_the_blank", "tasks")):
            job = client.post("/api/generations", headers=headers, json={"type": kind, "source_material_ids": [source.json()["id"]]})
            assert job.status_code == 201, job.text
            asyncio.run(process_generation(UUID(job.json()["id"])))
            completed = client.get(f"/api/generations/{job.json()['id']}", headers=headers).json()
            assert completed["status"] == "completed", completed
            artifact = client.get(f"/api/artifacts/{completed['artifact_id']}", headers=headers).json()
            assert artifact["type"] == kind
            assert artifact["content"][field]
            validate_content(kind, artifact["content"])
