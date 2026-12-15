import asyncio
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.tasks.generation import process_generation


def account(client: TestClient) -> dict[str, str]:
    email = f"hierarchy-{uuid4()}@example.com"
    assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
    response = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_class_subject_topic_hierarchy() -> None:
    with TestClient(app) as client:
        owner = account(client)
        stranger = account(client)
        classes = client.get("/api/classes", headers=owner).json()
        assert classes["total"] == 1
        assert classes["items"][0]["is_default"] is True

        classroom = client.post("/api/classes", headers=owner, json={"name": "7 класс"})
        assert classroom.status_code == 201, classroom.text
        class_id = classroom.json()["id"]
        subject = client.post("/api/projects", headers=owner, json={"name": "Алгебра", "class_folder_id": class_id})
        assert subject.status_code == 201, subject.text
        project_id = subject.json()["id"]
        assert subject.json()["class_folder_id"] == class_id
        assert client.post("/api/projects", headers=stranger, json={"name": "Чужой", "class_folder_id": class_id}).status_code == 404

        topics = client.get(f"/api/projects/{project_id}/topics", headers=owner).json()
        assert topics["total"] == 1
        assert topics["items"][0]["is_default"] is True
        topic = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Уравнения"})
        assert topic.status_code == 201, topic.text
        topic_id = topic.json()["id"]
        assert client.get(f"/api/projects/{project_id}/topics", headers=stranger).status_code == 404

        workspace_url = f"/api/projects/{project_id}/topics/{topic_id}/workspace"
        empty_workspace = client.get(workspace_url, headers=owner)
        assert empty_workspace.status_code == 200
        assert empty_workspace.json() == {"revision": 1, "state": None}
        saved = client.put(workspace_url, headers=owner, json={"revision": 1, "state": {"documents": [{"title": "Черновик"}]}})
        assert saved.status_code == 200, saved.text
        assert saved.json()["revision"] == 2
        assert client.get(workspace_url, headers=owner).json()["state"]["documents"][0]["title"] == "Черновик"
        assert client.put(workspace_url, headers=owner, json={"revision": 1, "state": {"documents": []}}).status_code == 409
        assert client.get(workspace_url, headers=stranger).status_code == 404

        artifact = client.post("/api/artifacts", headers=owner, json={
            "title": "Проверка", "type": "quiz", "project_id": project_id, "topic_folder_id": topic_id,
            "content": {"questions": [{"question": "2 + 2?", "options": ["3", "4"], "correct_index": 1}]},
        })
        assert artifact.status_code == 201, artifact.text
        assert artifact.json()["topic_folder_id"] == topic_id
        uploaded = client.post("/api/materials", headers=owner,
            data={"title": "Уравнения", "project_id": project_id, "topic_folder_id": topic_id},
            files={"file": ("equations.txt", b"x + 2 = 4", "text/plain")})
        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["topic_folder_id"] == topic_id
        source_id = uploaded.json()["id"]
        job = client.post("/api/generations", headers=owner, json={
            "type": "quiz", "project_id": project_id, "topic_folder_id": topic_id,
            "source_material_ids": [source_id],
        })
        assert job.status_code == 201, job.text
        asyncio.run(process_generation(UUID(job.json()["id"])))
        completed = client.get(f"/api/generations/{job.json()['id']}", headers=owner).json()
        assert completed["status"] == "completed"
        generated = client.get(f"/api/artifacts/{completed['artifact_id']}", headers=owner).json()
        assert generated["topic_folder_id"] == topic_id
        assert client.get(f"/api/artifacts?project_id={project_id}&topic_folder_id={topic_id}", headers=owner).json()["total"] == 2
        assert client.delete(f"/api/projects/{project_id}/topics/{topic_id}", headers=owner).status_code == 409
        assert client.post("/api/artifacts", headers=stranger, json={
            "title": "Чужой", "type": "quiz", "project_id": project_id, "topic_folder_id": topic_id,
            "content": {"questions": [{"question": "2 + 2?", "options": ["3", "4"], "correct_index": 1}]},
        }).status_code == 404
