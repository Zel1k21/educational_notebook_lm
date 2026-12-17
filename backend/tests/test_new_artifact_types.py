import asyncio
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tasks.generation import process_generation


EXAMPLES = {
    "notes": {"sections": [{"heading": "Тема", "body": "Краткое объяснение"}]},
    "flashcards": {"cards": [{"front": "Вопрос", "back": "Ответ"}]},
    "crossword": {"grid": ["КОТ", "И##", "Т##"], "clues": [
        {"number": 1, "direction": "across", "row": 0, "col": 0, "clue": "По горизонтали", "answer": "КОТ"},
        {"number": 1, "direction": "down", "row": 0, "col": 0, "clue": "По вертикали", "answer": "КИТ"},
    ]},
}


@pytest.mark.parametrize("artifact_type", ["notes", "flashcards", "crossword"])
def test_new_type_create_edit_restore_and_generate(artifact_type: str, monkeypatch) -> None:
    monkeypatch.setattr("app.api.generations.run_generation.apply_async", lambda **kwargs: None)
    with TestClient(app) as client:
        email = f"newtype-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        project_id = client.get("/api/projects", headers=headers).json()["items"][0]["id"]
        assert client.post(f"/api/projects/{project_id}/topics", headers=headers, json={"name": "Тема"}).status_code == 201
        content = EXAMPLES[artifact_type]
        created = client.post("/api/artifacts", headers=headers, json={"title": "Материал", "type": artifact_type, "project_id": project_id, "content": content})
        assert created.status_code == 201, created.text
        artifact_id = created.json()["id"]
        updated = client.put(f"/api/artifacts/{artifact_id}", headers=headers, json={"revision": 1, "title": "Правка", "content": content})
        assert updated.status_code == 200, updated.text
        assert updated.json()["revision"] == 2
        restored = client.post(f"/api/artifacts/{artifact_id}/restore", headers=headers, json={"revision": 2, "version_number": 1})
        assert restored.status_code == 200, restored.text
        assert restored.json()["revision"] == 3

        upload = client.post("/api/materials", headers=headers, data={"title": "Источник", "project_id": project_id}, files={"file": ("source.txt", b"Learning material", "text/plain")})
        assert upload.status_code == 201, upload.text
        job = client.post("/api/generations", headers=headers, json={"type": artifact_type, "project_id": project_id, "source_material_ids": [upload.json()["id"]]})
        assert job.status_code == 201, job.text
        asyncio.run(process_generation(UUID(job.json()["id"])))
        completed = client.get(f"/api/generations/{job.json()['id']}", headers=headers)
        assert completed.json()["status"] == "completed"
        generated = client.get(f"/api/artifacts/{completed.json()['artifact_id']}", headers=headers)
        assert generated.status_code == 200
        assert generated.json()["type"] == artifact_type


def test_crossword_rejects_mismatched_grid() -> None:
    with TestClient(app) as client:
        email = f"crossword-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        broken = {"grid": ["КОТ", "И##", "Т##"], "clues": [
            {"number": 1, "direction": "across", "row": 0, "col": 0, "clue": "Неверно", "answer": "КИТ"},
        ]}
        response = client.post("/api/artifacts", headers=headers, json={"title": "Кроссворд", "type": "crossword", "content": broken})
        assert response.status_code == 422
