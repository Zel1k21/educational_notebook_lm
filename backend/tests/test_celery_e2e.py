import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.skipif(os.getenv("E2E_CELERY") != "1", reason="Requires dedicated test worker and queue")
@pytest.mark.parametrize("artifact_type", ["presentation", "crossword"])
def test_redis_celery_worker_creates_artifact(artifact_type: str) -> None:
    with TestClient(app) as client:
        email = f"celery-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        upload = client.post("/api/materials", headers=headers, data={"title": "Geometry"}, files={"file": ("geometry.txt", b"Geometry notes", "text/plain")})
        assert upload.status_code == 201, upload.text
        created = client.post("/api/generations", headers=headers, json={"type": artifact_type, "source_material_ids": [upload.json()["id"]]})
        assert created.status_code == 201, created.text
        job_id = created.json()["id"]
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            response = client.get(f"/api/generations/{job_id}", headers=headers)
            assert response.status_code == 200
            job = response.json()
            if job["status"] in {"completed", "failed"}:
                break
            time.sleep(0.25)
        else:
            pytest.fail("Celery worker did not finish within 20 seconds")
        assert job["status"] == "completed", job
        artifact = client.get(f"/api/artifacts/{job['artifact_id']}", headers=headers)
        assert artifact.status_code == 200
        assert artifact.json()["type"] == artifact_type
