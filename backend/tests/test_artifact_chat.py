import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.api.artifact_chat import _substantial_change


class FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"title": "Исправленный тест", "content": {"questions": [{"question": "Сколько будет 3 + 3?", "options": ["5", "6"], "correct_index": 1}]}})}}]}


class FakeClient:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def post(self, *args, **kwargs):
        return FakeResponse()


def test_ai_edit_proposal_can_be_applied(monkeypatch) -> None:
    monkeypatch.setenv("CLOUDRU_API_KEY", "test-key")
    monkeypatch.setattr("app.api.artifact_chat.httpx.AsyncClient", FakeClient)
    with TestClient(app) as client:
        email = f"artifact-edit-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        project = client.get("/api/projects", headers=headers).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=headers, json={"name": "Тема"}).json()
        artifact = client.post("/api/artifacts", headers=headers, json={"title": "Тест", "type": "quiz", "content": {"questions": [{"question": "2 + 2?", "options": ["3", "4"], "correct_index": 1}]}, "project_id": project["id"], "topic_folder_id": topic["id"]}).json()
        response = client.post(f"/api/projects/{project['id']}/artifacts/{artifact['id']}/edit", headers=headers, json={"message": "Замени вопрос"})
        assert response.status_code == 200, response.text
        update = response.json()["artifact_update"]
        update["content"]["editor_state"] = {"kind": "test", "blocks": [{"kind": "question", "prompt": "Сколько будет 3 + 3?"}]}
        saved = client.put(f"/api/artifacts/{artifact['id']}", headers=headers, json=update)
        assert saved.status_code == 200, saved.text
        assert saved.json()["title"] == "Исправленный тест"
        assert saved.json()["revision"] == artifact["revision"] + 1
        assert saved.json()["content"]["editor_state"]["blocks"][0]["prompt"] == "Сколько будет 3 + 3?"
        versions = client.get(f"/api/artifacts/{artifact['id']}/versions", headers=headers).json()
        assert versions["total"] == 1
        assert versions["items"][0]["content"]["questions"][0]["question"] == "2 + 2?"


def test_regeneration_rejects_near_identical_question() -> None:
    before = {"questions": [{"question": "Сколько будет 2 + 2?", "options": ["3", "4"], "correct_index": 1}]}
    near = {"questions": [{"question": "Сколько будет 2 + 2?!", "options": ["3", "4"], "correct_index": 1}]}
    different = {"questions": [{"question": "Объясни, почему сумма двух чётных чисел чётная", "options": ["Сумма кратна двум", "Сумма нечётная"], "correct_index": 0}]}
    assert not _substantial_change("quiz", before, near, "regenerate")
    assert _substantial_change("quiz", before, different, "regenerate")


def test_single_flashcard_edit_changes_only_selected_card() -> None:
    before = {"cards": [{"front": "Первый вопрос", "back": "Первый ответ"}, {"front": "Второй вопрос", "back": "Второй ответ"}]}
    after = {"cards": [{"front": "Первый вопрос", "back": "Первый ответ"}, {"front": "Почему площадь прямоугольника равна произведению сторон?", "back": "Его можно разбить на ряды единичных квадратов."}]}
    assert _substantial_change("flashcards", before, after, "single_flashcard", 1)
    after["cards"][0]["back"] = "Изменённый первый ответ"
    assert not _substantial_change("flashcards", before, after, "single_flashcard", 1)


def test_single_flashcard_proposal_preserves_other_cards(monkeypatch) -> None:
    monkeypatch.setenv("CLOUDRU_API_KEY", "test-key")

    class SingleCardClient(FakeClient):
        async def post(self, *args, **kwargs):
            class Response(FakeResponse):
                def json(self):
                    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                        "front": "Почему площадь прямоугольника равна произведению сторон?",
                        "back": "Его можно разбить на ряды единичных квадратов.",
                    })}}]}

            return Response()

    monkeypatch.setattr("app.api.artifact_chat.httpx.AsyncClient", SingleCardClient)
    with TestClient(app) as client:
        email = f"card-edit-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        project = client.get("/api/projects", headers=headers).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=headers, json={"name": "Тема"}).json()
        cards = [{"front": "Первый вопрос", "back": "Первый ответ"}, {"front": "Второй вопрос", "back": "Второй ответ"}]
        artifact = client.post("/api/artifacts", headers=headers, json={"title": "Карточки", "type": "flashcards", "content": {"cards": cards}, "project_id": project["id"], "topic_folder_id": topic["id"]}).json()
        response = client.post(f"/api/projects/{project['id']}/artifacts/{artifact['id']}/edit", headers=headers, json={"message": "Замени вторую карточку", "mode": "single_flashcard", "target_index": 1})
        assert response.status_code == 200, response.text
        update = response.json()["artifact_update"]
        assert update["title"] == artifact["title"]
        assert update["content"]["cards"][0] == cards[0]
        assert update["content"]["cards"][1]["front"] != cards[1]["front"]
        saved = client.put(f"/api/artifacts/{artifact['id']}", headers=headers, json=update)
        assert saved.status_code == 200, saved.text
        assert saved.json()["content"]["cards"] == update["content"]["cards"]


def test_single_flashcard_retries_temporary_ai_connection_error(monkeypatch) -> None:
    monkeypatch.setenv("CLOUDRU_API_KEY", "test-key")
    attempts = []

    class RetryClient(FakeClient):
        async def post(self, *args, **kwargs):
            attempts.append(1)
            if len(attempts) == 1:
                raise httpx.ConnectError("temporary DNS failure")

            class Response(FakeResponse):
                def json(self):
                    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                        "front": "Почему площадь прямоугольника равна произведению сторон?",
                        "back": "Его можно разбить на ряды единичных квадратов.",
                    })}}]}

            return Response()

    async def no_wait(_seconds):
        pass

    monkeypatch.setattr("app.api.artifact_chat.httpx.AsyncClient", RetryClient)
    monkeypatch.setattr("app.api.artifact_chat.asyncio.sleep", no_wait)
    with TestClient(app) as client:
        email = f"card-retry-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        project = client.get("/api/projects", headers=headers).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=headers, json={"name": "Тема"}).json()
        artifact = client.post("/api/artifacts", headers=headers, json={"title": "Карточки", "type": "flashcards", "content": {"cards": [{"front": "Второй вопрос", "back": "Второй ответ"}]}, "project_id": project["id"], "topic_folder_id": topic["id"]}).json()
        response = client.post(f"/api/projects/{project['id']}/artifacts/{artifact['id']}/edit", headers=headers, json={"message": "Замени карточку", "mode": "single_flashcard", "target_index": 0})
        assert response.status_code == 200, response.text
        assert len(attempts) == 2


def test_fill_in_the_blank_edit_retries_invalid_gap(monkeypatch) -> None:
    monkeypatch.setenv("CLOUDRU_API_KEY", "test-key")
    attempts = []

    class RetryClient(FakeClient):
        async def post(self, *args, **kwargs):
            attempts.append(kwargs["json"]["messages"])
            text = (
                "Сложение объединяет [[несколько слов]] в одном выражении."
                if len(attempts) == 1 else
                "Вычисли сумму, затем [[проверь]] полученный ответ."
            )

            class Response(FakeResponse):
                def json(self):
                    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"title": "Пропуски", "content": {"tasks": [{"text": text, "bank": False}]}})}}]}

            return Response()

    monkeypatch.setattr("app.api.artifact_chat.httpx.AsyncClient", RetryClient)
    with TestClient(app) as client:
        email = f"fill-edit-{uuid4()}@example.com"
        assert client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"}).status_code == 201
        token = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        project = client.get("/api/projects", headers=headers).json()["items"][0]
        topic = client.post(f"/api/projects/{project['id']}/topics", headers=headers, json={"name": "Тема"}).json()
        artifact = client.post("/api/artifacts", headers=headers, json={"title": "Пропуски", "type": "fill_in_the_blank", "content": {"tasks": [{"text": "Сложение [[объединяет]] несколько количеств в одно.", "bank": False}]}, "project_id": project["id"], "topic_folder_id": topic["id"]}).json()
        response = client.post(f"/api/projects/{project['id']}/artifacts/{artifact['id']}/edit", headers=headers, json={"message": "Перегенерируй задания", "mode": "regenerate"})
        assert response.status_code == 200, response.text
        assert len(attempts) == 2
        assert response.json()["artifact_update"]["content"]["tasks"][0]["text"] == "Вычисли сумму, затем [[проверь]] полученный ответ."
