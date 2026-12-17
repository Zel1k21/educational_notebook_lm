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
        assert topics["total"] == 0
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


def test_delete_populated_hierarchy() -> None:
    with TestClient(app) as client:
        owner = account(client)
        classroom = client.post("/api/classes", headers=owner, json={"name": "8 класс"}).json()
        class_id = classroom["id"]

        def create_subject_with_material(name: str) -> tuple[str, str, str]:
            project = client.post("/api/projects", headers=owner, json={"name": name, "class_folder_id": class_id}).json()
            project_id = project["id"]
            topic = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).json()
            topic_id = topic["id"]
            material = client.post("/api/materials", headers=owner, data={"title": "Источник", "project_id": project_id, "topic_folder_id": topic_id}, files={"file": ("source.txt", b"Source text", "text/plain")})
            assert material.status_code == 201, material.text
            return project_id, topic_id, material.json()["id"]

        project_id, topic_id, material_id = create_subject_with_material("Алгебра")
        publication = client.post("/api/publications", headers=owner, json={"project_id": project_id, "topic_folder_id": topic_id, "document_key": "lesson", "html": "<h1>Lesson</h1>"})
        assert publication.status_code == 200, publication.text
        token = publication.json()["token"]
        assert client.delete(f"/api/projects/{project_id}/topics/{topic_id}", headers=owner).status_code == 409
        assert client.delete(f"/api/projects/{project_id}/topics/{topic_id}?with_contents=true", headers=owner).status_code == 204
        assert client.get(f"/api/materials/{material_id}", headers=owner).status_code == 404
        assert client.get(f"/api/publications/{token}/file").status_code == 404
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 204

        project_id, topic_id, material_id = create_subject_with_material("Геометрия")
        publication = client.post("/api/publications", headers=owner, json={"project_id": project_id, "topic_folder_id": topic_id, "document_key": "lesson", "html": "<h1>Geometry</h1>"})
        assert publication.status_code == 200
        token = publication.json()["token"]
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 409
        assert client.delete(f"/api/projects/{project_id}?with_contents=true", headers=owner).status_code == 204
        assert client.get(f"/api/materials/{material_id}", headers=owner).status_code == 404
        assert client.get(f"/api/publications/{token}/file").status_code == 404

        project_id, topic_id, material_id = create_subject_with_material("Физика")
        assert client.delete(f"/api/classes/{class_id}", headers=owner).status_code == 409
        assert client.delete(f"/api/classes/{class_id}?with_contents=true", headers=owner).status_code == 204
        assert client.get(f"/api/materials/{material_id}", headers=owner).status_code == 404
        assert all(item["id"] != class_id for item in client.get("/api/classes", headers=owner).json()["items"])


def test_delete_populated_default_class_recreates_defaults() -> None:
    with TestClient(app) as client:
        owner = account(client)
        class_id = client.get("/api/classes", headers=owner).json()["items"][0]["id"]
        project_id = client.get("/api/projects", headers=owner).json()["items"][0]["id"]
        topic_id = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).json()["id"]
        material = client.post("/api/materials", headers=owner, data={"title": "Источник", "project_id": project_id, "topic_folder_id": topic_id}, files={"file": ("source.txt", b"Source text", "text/plain")})
        assert material.status_code == 201
        assert client.delete(f"/api/classes/{class_id}?with_contents=true", headers=owner).status_code == 204
        classes = client.get("/api/classes", headers=owner).json()["items"]
        projects = client.get("/api/projects", headers=owner).json()["items"]
        assert len(classes) == len(projects) == 1
        assert classes[0]["id"] != class_id and classes[0]["is_default"]
        assert projects[0]["id"] != project_id and projects[0]["class_folder_id"] == classes[0]["id"]
        assert client.get(f"/api/materials/{material.json()['id']}", headers=owner).status_code == 404
