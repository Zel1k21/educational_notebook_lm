import json
from pathlib import Path


PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
SUPPORTED_TYPES = {"presentation", "quiz", "infographic", "flashcards", "lesson_plan", "crossword", "notes", "fill_in_the_blank"}


def load_prompt_template(artifact_type: str) -> dict:
    if artifact_type not in SUPPORTED_TYPES:
        raise ValueError(f"Неизвестный тип артефакта: {artifact_type}")

    path = PROMPTS_DIR / f"{artifact_type}.json"
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def build_prompt(artifact_type: str, parameters: dict, source_text: str) -> dict:
    if artifact_type not in SUPPORTED_TYPES:
        raise ValueError(f"Неизвестный тип артефакта: {artifact_type}")
    if not source_text.strip():
        raise ValueError("Исходный материал пуст")

    template = load_prompt_template(artifact_type)
    values = {**template["defaults"], **parameters, "source_text": source_text}
    return {
        "system_prompt": template["system_prompt"],
        "user_prompt": template["user_prompt"].format(**values),
        "temperature": template["temperature"],
    }
