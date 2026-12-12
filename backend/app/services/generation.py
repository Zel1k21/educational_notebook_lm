from typing import Protocol

from app.schemas.artifacts import ArtifactType
from app.services.artifact_validation import validate_content


class GenerationProvider(Protocol):
    async def generate(self, artifact_type: ArtifactType, source_titles: list[str], parameters: dict) -> dict: ...


class TestGenerationProvider:
    """Explicit test adapter; replace this class when GigaChat integration is available."""

    async def generate(self, artifact_type: ArtifactType, source_titles: list[str], parameters: dict) -> dict:
        title = source_titles[0]
        if artifact_type == "quiz":
            content = {"questions": [{"question": f"Проверочный вопрос по теме «{title}»", "options": ["Вариант А", "Вариант Б"], "correct_index": 0}]}
        elif artifact_type == "presentation":
            content = {"slides": [{"title": title, "body": "Тестовый слайд. Замените адаптер для реальной генерации."}]}
        elif artifact_type == "infographic":
            content = {"sections": [{"heading": title, "text": "Тестовый раздел. Замените адаптер для реальной генерации."}]}
        elif artifact_type == "notes":
            content = {"sections": [{"heading": title, "body": "Тестовый конспект. Замените адаптер для реальной генерации."}]}
        elif artifact_type == "flashcards":
            content = {"cards": [{"front": f"Что вы знаете о теме «{title}»?", "back": "Тестовый ответ."}]}
        else:
            content = {"grid": ["КОТ", "И##", "Т##"], "clues": [
                {"number": 1, "direction": "across", "row": 0, "col": 0, "clue": "Тестовое слово по горизонтали", "answer": "КОТ"},
                {"number": 1, "direction": "down", "row": 0, "col": 0, "clue": "Тестовое слово по вертикали", "answer": "КИТ"},
            ]}
        validate_content(artifact_type, content)
        return content


provider: GenerationProvider = TestGenerationProvider()
