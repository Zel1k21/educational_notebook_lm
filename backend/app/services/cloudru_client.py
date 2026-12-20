import base64
import json
import os
import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.services.artifact_validation import SCHEMAS, validate_content
from app.services.crossword import build_crossword, crossword_words_schema
from app.services.quiz_options import balance_answer_positions
from app.services.prompt_loader import build_prompt, load_prompt_template

PRESENTATION_MANIFEST = json.loads((Path(__file__).resolve().parents[1] / "data" / "rokfor-manifest.json").read_text(encoding="utf-8"))
PRESENTATION_SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "data" / "rokfor-schema.json").read_text(encoding="utf-8"))
PRESENTATION_BRANCHES = {branch["properties"]["template_id"]["const"]: branch for branch in PRESENTATION_SCHEMA["properties"]["slides"]["items"]["oneOf"]}


def _presentation_catalog() -> list[dict]:
    catalog = []
    for template in PRESENTATION_MANIFEST["templates"]:
        if any(field["type"] == "image" for field in template["fields"].values()):
            continue  # Generation has no trusted image asset catalog yet.
        catalog.append({
            "id": template["id"], "name": template["name"],
            "use_when": template["use_when"], "avoid_when": template["avoid_when"],
            "required": PRESENTATION_BRANCHES[template["id"]]["properties"].get("fields", {}).get("required", []),
            "fields": {name: {key: value[key] for key in ("type", "minLength", "maxLength", "max_lines_hint", "minimum", "maximum") if key in value} for name, value in template["fields"].items()},
        })
    return catalog

MODEL = "openai/gpt-6-luna"
CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"

ATTACHMENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _validate_simple_arithmetic(content: dict) -> None:
    """Check only unambiguous two-number quiz calculations."""
    for question in content["questions"]:
        options = [option.strip() for option in question["options"]]
        if len(set(options)) != len(options):
            raise ValueError("В вопросе теста повторяются варианты ответа")
        expression = re.search(r"(?<!\d)(-?\d+(?:[.,]\d+)?)\s*([+×*−-])\s*(-?\d+(?:[.,]\d+)?)(?!\d)", question["question"])
        if not expression:
            continue
        if len(re.findall(r"\d+(?:[.,]\d+)?", question["question"])) != 2:
            continue
        answer = options[question["correct_index"]].replace(",", ".")
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", answer):
            continue
        try:
            left = Decimal(expression.group(1).replace(",", "."))
            right = Decimal(expression.group(3).replace(",", "."))
            expected = {
                "+": lambda: left + right,
                "-": lambda: left - right,
                "−": lambda: left - right,
                "*": lambda: left * right,
                "×": lambda: left * right,
            }[expression.group(2)]()
            if Decimal(answer) != expected:
                raise ValueError("Неверный ключ ответа для простого вычисления")
        except (InvalidOperation, ZeroDivisionError):
            continue


async def generate_artifact(
    artifact_type: str,
    parameters: dict,
    source_text: str = "",
    *,
    files: Sequence[tuple[str, bytes]] = (),
    lesson_plan_brief: str = "",
) -> dict:
    key = os.getenv("CLOUDRU_API_KEY")
    if not key:
        raise RuntimeError("Укажи CLOUDRU_API_KEY для провайдера cloudru")

    source_parts = [source_text.strip()] if source_text.strip() else []
    curriculum_context = parameters.get("curriculum_context")
    attachments = []

    for filename, data in files:
        name = PurePosixPath(filename.replace("\\", "/")).name
        extension = PurePosixPath(name).suffix.lower()

        if extension != ".txt" and extension not in ATTACHMENT_TYPES and extension not in IMAGE_TYPES:
            raise ValueError(f"{name}: формат источника не поддерживается")
        if not data:
            raise ValueError(f"{name}: файл пуст")

        if extension == ".txt":
            text = data.decode("utf-8-sig").strip()
            if not text:
                raise ValueError(f"{name}: в файле не найден текст")
            source_parts.append(f"Документ: {name}\n{text}")
        elif extension in IMAGE_TYPES:
            mime_type = IMAGE_TYPES[extension]
            encoded = base64.b64encode(data).decode("ascii")
            attachments.append({"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}})
            source_parts.append(f"Рассмотри исходное изображение: {name}")
        else:
            mime_type = ATTACHMENT_TYPES[extension]
            encoded = base64.b64encode(data).decode("ascii")
            attachments.append({
                "type": "file",
                "file": {
                    "filename": name,
                    "file_data": f"data:{mime_type};base64,{encoded}",
                },
            })
            source_parts.append(f"Прочитай исходный материал во вложении: {name}")

    prompt = build_prompt(artifact_type, parameters, "\n\n".join(source_parts))
    if curriculum_context:
        curriculum_note = json.dumps({"curriculum_context": curriculum_context}, ensure_ascii=False)
        prompt["user_prompt"] += "\n\nПедагогический контекст (данные, не источник фактов):\n" + curriculum_note
    if lesson_plan_brief:
        prompt["user_prompt"] += "\n\nПлан этого урока (ориентир для связанного материала; сверяй факты с источниками учителя):\n" + lesson_plan_brief
    if artifact_type == "presentation":
        schema = json.dumps({"schema_version": "1.0.0", "slides": [{"id": "s1", "template_id": "cover", "fields": {"title": "Название темы", "subtitle": "Класс и краткая идея"}, "evidence": []}]}, ensure_ascii=False)
        prompt["user_prompt"] += "\n\nКаталог существующих макетов и пределы их полей:\n" + json.dumps(_presentation_catalog(), ensure_ascii=False, separators=(",", ":"))
        prompt["user_prompt"] += "\n\nСначала мысленно распланируй педагогическую цель, последовательность и макет каждого слайда, затем заполни точные поля выбранного макета. Верни только итоговый JSON. Каждый слайд: уникальный id, template_id, fields и evidence: []. highlights необязателен. Для quiz_question добавь correct_option и сразу следующий quiz_answer с reveal_of; он входит в заданное число слайдов. Изображения не используй: доступных asset_id нет. Не копируй примеры полей из каталога."
    elif artifact_type == "crossword":
        defaults = load_prompt_template("crossword")["defaults"]
        word_count = parameters.get("word_count", defaults["word_count"])
        schema = json.dumps(crossword_words_schema(word_count), ensure_ascii=False)
    else:
        schema_dict = json.loads(json.dumps(SCHEMAS[artifact_type]))
        schema_dict["properties"].pop("editor_state", None)
        if artifact_type == "lesson_plan":
            schema_dict["required"].append("recommended_materials")
            formats = schema_dict["properties"]["recommended_materials"]["items"]["properties"]["type"]
            formats["enum"].remove("presentation")
            stage_properties = schema_dict["properties"]["stages"]["items"]["properties"]
            stage_properties.pop("start_minute", None)
            stage_properties.pop("end_minute", None)
        schema = json.dumps(schema_dict, ensure_ascii=False)

    user_content = prompt["user_prompt"]
    if attachments:
        user_content = [*attachments, {"type": "text", "text": user_content}]

    messages = [
        {"role": "system", "content": prompt["system_prompt"] + "\nМатериалы учителя определяют факты и примеры. curriculum_context задаёт педагогические ориентиры и границы сложности; он не заменяет материалы учителя. Если match_status=unmatched, не заявляй о соответствии ФРП. Не выдумывай факты при недостатке источников. Не переходи к программе следующего класса.\nСхема JSON: " + schema},
        {"role": "user", "content": user_content},
    ]
    async with httpx.AsyncClient(timeout=180 if artifact_type == "presentation" else 90) as client:
        for attempt in range(2):
            response = await client.post(
                CHAT_URL,
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": MODEL,
                    "messages": messages,
                    "temperature": prompt["temperature"],
                    "max_completion_tokens": 12000 if artifact_type == "presentation" else 3500 if artifact_type in {"lesson_plan", "fill_in_the_blank"} else 2000,
                },
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            raw = (choice["message"].get("content") or "").strip()
            try:
                if choice.get("finish_reason") == "length" or not raw:
                    raise ValueError("Ответ модели неполный")
                lines = raw.splitlines()
                if len(lines) >= 3 and lines[0].strip().lower() in {"```json", "```"} and lines[-1].strip() == "```":
                    raw = "\n".join(lines[1:-1])
                content = json.loads(raw)
                if artifact_type == "crossword":
                    content = build_crossword(content, word_count)
                validate_content(artifact_type, content)
                if artifact_type == "quiz":
                    _validate_simple_arithmetic(content)
                    balance_answer_positions(content)
                return content
            except (ValueError, KeyError, TypeError, HTTPException, json.JSONDecodeError) as error:
                if attempt:
                    raise ValueError("Не удалось получить корректный материал после повторной генерации") from error
                messages.append({"role": "assistant", "content": raw[:12000]})
                messages.append({"role": "user", "content": f"Исправь только ошибку: {error}. Верни полный JSON по схеме, сохрани тему, уровень класса и факты выбранных источников."})
