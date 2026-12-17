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
        elif artifact_type == "lesson_plan":
            content = {"title": title, "objectives": [f"Объяснить основные понятия темы «{title}»"], "stages": [{"title": "Введение", "duration_minutes": 10, "activity": "Учитель объясняет тему, ученики задают вопросы."}, {"title": "Практика", "duration_minutes": 35, "activity": "Ученики выполняют задания по теме и обсуждают ответы."}], "recommended_materials": [{"type": "quiz", "reason": "Позволяет проверить понимание темы после объяснения."}, {"type": "flashcards", "reason": "Помогают повторить основные понятия перед практикой."}]}
        elif artifact_type == "fill_in_the_blank":
            content = {"tasks": [{"text": f"Изучаем тему «{title}». Вставьте [[термин]] в подходящее место и объясните его значение.", "bank": True}]}
        else:
            content = {"grid": ["КОТ", "И##", "Т##"], "clues": [
                {"number": 1, "direction": "across", "row": 0, "col": 0, "clue": "Тестовое слово по горизонтали", "answer": "КОТ"},
                {"number": 1, "direction": "down", "row": 0, "col": 0, "clue": "Тестовое слово по вертикали", "answer": "КИТ"},
            ]}
        validate_content(artifact_type, content)
        return content


provider: GenerationProvider = TestGenerationProvider()
