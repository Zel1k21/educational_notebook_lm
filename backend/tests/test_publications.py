from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def account(client: TestClient) -> dict[str, str]:
    email = f"publish-{uuid4()}@example.com"
    assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
    token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_published_page_can_be_opened_in_another_browser() -> None:
    with TestClient(app) as client:
        owner = account(client)
        stranger = account(client)
        project = client.get("/api/projects", headers=owner).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=owner, json={"name": "Тема"}).json()
        payload = {"project_id": project["id"], "topic_folder_id": topic["id"], "document_key": "lesson-1", "html": "<!doctype html><title>Lesson</title><p>Hello</p>", "is_private": False}
        created = client.post("/api/publications", headers=owner, json=payload)
        assert created.status_code == 200, created.text
        token = created.json()["token"]
        opened = client.get(f"/api/publications/{token}/file")
        assert opened.status_code == 200
        assert b"Hello" in opened.content
        assert opened.headers["content-security-policy"] == "sandbox allow-scripts"
        updated = client.post("/api/publications", headers=owner, json={**payload, "is_private": True})
        assert updated.status_code == 200
        private_token = updated.json()["token"]
        assert private_token != token
        assert client.get(f"/api/publications/{token}/file").status_code == 404
        assert client.get(f"/api/publications/{private_token}/file").status_code == 404
        assert client.get(f"/api/publications/{private_token}/file", headers=stranger).status_code == 404
        assert client.get(f"/api/publications/{private_token}/file", headers=owner).status_code == 200


def test_solution_scoring_access_and_retries() -> None:
    import json
    from urllib.parse import quote

    with TestClient(app) as client:
        owner, other = account(client), account(client)
        project = client.get("/api/projects", headers=owner).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=owner, json={"name": "Тема"}).json()
        spec = {"version": str(uuid4()), "title": "Тест 1", "kind": "test", "gradeNumber": "5", "keys": [["true", "false"], ["Ответ"]]}
        page = "<!--assignment:" + quote(json.dumps(spec)) + "--><!doctype html>"
        token = client.post("/api/publications", headers=owner, json={
            "project_id": project["id"], "topic_folder_id": topic["id"],
            "document_key": "test", "html": page,
        }).json()["token"]
        url = f"/api/publications/{token}/solutions"
        work = {"attempt": str(uuid4()), "surname": "Иванов", "first": "Иван", "grade": "5А",
                "version": spec["version"], "answers": [["false", "true"], [" ответ "]], "score": 2}
        assert client.post(url, json={**work, "first": " "}).status_code == 422
        assert client.post(url, json={**work, "version": str(uuid4())}).status_code == 409
        assert client.post(url, json={**work, "grade": "6А"}).status_code == 422
        for _ in range(2):
            assert client.post(url, json=work).status_code == 204
        results = "/api/publications/solutions"
        assert client.get(results, headers=other).json() == []
        row, = client.get(results, headers=owner).json()
        assert (row["student"], row["grade"], row["score"], row["total"]) == ("Иванов Иван", "5А", 1, 2)
