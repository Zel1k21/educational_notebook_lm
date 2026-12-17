from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def headers(client: TestClient) -> dict[str, str]:
    email = f"project-{uuid4()}@example.com"
    assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_projects_organize_materials_and_artifacts() -> None:
    content = {"questions": [{"question": "2 + 2?", "options": ["3", "4"], "correct_index": 1}]}
    with TestClient(app) as client:
        owner = headers(client)
        stranger = headers(client)
        projects = client.get("/api/projects", headers=owner)
        assert projects.status_code == 200
        assert projects.json()["total"] == 1
        default_id = projects.json()["items"][0]["id"]
        assert projects.json()["items"][0]["is_default"] is True
        assert client.delete(f"/api/projects/{default_id}", headers=owner).status_code == 409
        assert client.post("/api/projects", headers=owner, json={"name": "   "}).status_code == 422

        created = client.post("/api/projects", headers=owner, json={"name": "Geometry"})
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]
        assert client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Тема"}).status_code == 201
        assert client.post(f"/api/projects/{default_id}/topics", headers=owner, json={"name": "Тема"}).status_code == 201
        assert client.get(f"/api/projects/{project_id}", headers=stranger).status_code == 404
        assert client.patch(f"/api/projects/{project_id}", headers=owner, json={"name": "Geometry 7"}).json()["name"] == "Geometry 7"

        upload = client.post("/api/materials", headers=owner, data={"title": "Notes", "project_id": project_id}, files={"file": ("notes.txt", b"Geometry notes", "text/plain")})
        assert upload.status_code == 201, upload.text
        material_id = upload.json()["id"]
        assert upload.json()["project_id"] == project_id
        artifact = client.post("/api/artifacts", headers=owner, json={"title": "Quiz", "type": "quiz", "content": content, "project_id": project_id})
        assert artifact.status_code == 201, artifact.text
        artifact_id = artifact.json()["id"]
        assert artifact.json()["project_id"] == project_id
        assert client.get(f"/api/materials?project_id={project_id}", headers=owner).json()["total"] == 1
        assert client.get(f"/api/artifacts?project_id={default_id}", headers=owner).json()["total"] == 0
        assert client.get(f"/api/materials?project_id={project_id}", headers=stranger).status_code == 404
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 409

        wrong_project = client.post("/api/generations", headers=owner, json={"type": "quiz", "project_id": default_id, "source_material_ids": [material_id]})
        assert wrong_project.status_code == 422
        assert client.patch(f"/api/materials/{material_id}/project", headers=owner, json={"project_id": default_id}).json()["project_id"] == default_id
        assert client.patch(f"/api/artifacts/{artifact_id}/project", headers=owner, json={"project_id": default_id}).json()["project_id"] == default_id
        topic_id = client.get(f"/api/projects/{project_id}/topics", headers=owner).json()["items"][0]["id"]
        assert client.delete(f"/api/projects/{project_id}/topics/{topic_id}", headers=owner).status_code == 204
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 204
        assert client.get(f"/api/projects/{project_id}", headers=owner).status_code == 404
        assert client.delete(f"/api/materials/{material_id}", headers=owner).status_code == 204


def test_class_and_subject_can_be_renamed_and_deleted_when_empty() -> None:
    with TestClient(app) as client:
        owner = headers(client)
        other = headers(client)
        classroom = client.post("/api/classes", headers=owner, json={"name": "6 класс"}).json()
        class_id = classroom["id"]
        assert client.patch(f"/api/classes/{class_id}", headers=other, json={"name": "Чужой"}).status_code == 404
        assert client.patch(f"/api/classes/{class_id}", headers=owner, json={"name": "7 класс"}).json()["name"] == "7 класс"
        subject = client.post("/api/projects", headers=owner, json={"name": "Алгебра", "class_folder_id": class_id}).json()
        project_id = subject["id"]
        assert client.patch(f"/api/projects/{project_id}", headers=owner, json={"name": "Математика"}).json()["name"] == "Математика"
        assert client.delete(f"/api/classes/{class_id}", headers=owner).status_code == 409
        topic = client.post(f"/api/projects/{project_id}/topics", headers=owner, json={"name": "Дроби"}).json()
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 409
        assert client.delete(f"/api/projects/{project_id}/topics/{topic['id']}", headers=owner).status_code == 204
        assert client.delete(f"/api/projects/{project_id}", headers=owner).status_code == 204
        assert client.delete(f"/api/classes/{class_id}", headers=owner).status_code == 204
