import json
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def build_prompt(
    artifact_type: str,
    parameters: dict,
    source_text: str
) -> dict:
    if artifact_type not in {"presentation", "quiz", "infographic", "lesson_plan"}:
        raise ValueError("Неизвестный тип артефакта")

    if not source_text.strip():
        raise ValueError("Исходный материал пуст")

    path = PROMPTS_DIR / f"{artifact_type}.json"

    with path.open(encoding="utf-8") as file:
        template = json.load(file)

    values = {
        **template["defaults"],
        **parameters,
        "source_text": source_text
    }

    return {
        "system_prompt": template["system_prompt"],
        "user_prompt": template["user_prompt"].format(**values),
        "temperature": template["temperature"]
    }