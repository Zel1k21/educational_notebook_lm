import re
from fastapi import HTTPException
from app.services.pedagogy import check_text_sources, check, SourceIssue, WARNINGS, FAILED, INSUFFICIENT
import base64
import json
import os
from collections.abc import Sequence
from pathlib import PurePosixPath

import httpx

from app.services.math_notation import normalize_generated_math
from app.services.presentation import contract, check_deck
from app.services.artifact_validation import SCHEMAS, validate_content
from app.services.crossword import build_crossword, crossword_words_schema
from app.services.quiz_options import balance_answer_positions
from app.services.prompt_loader import build_prompt, load_prompt_template

MODEL = "openai/gpt-6-luna"
CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"

ATTACHMENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


async def generate_artifact(
    artifact_type: str,
    parameters: dict,
    source_text: str = "",
    *,
    files: Sequence[tuple[str, bytes]] = (),
) -> dict:
    key = os.getenv("CLOUDRU_API_KEY")
    if not key:
        raise RuntimeError("Укажи CLOUDRU_API_KEY для провайдера cloudru")

    source_parts = [source_text.strip()] if source_text.strip() else []
    attachments = []
    texts = list(source_parts)

    for filename, data in files:
        name = PurePosixPath(filename.replace("\\", "/")).name
        extension = PurePosixPath(name).suffix.lower()

        if extension != ".txt" and extension not in ATTACHMENT_TYPES and extension not in IMAGE_TYPES:
            raise ValueError(f"{name}: формат источника не поддерживается")
        if not data:
            raise SourceIssue(INSUFFICIENT)

        if extension == ".txt":
            text = data.decode("utf-8-sig").strip()
            if not text:
                raise SourceIssue(INSUFFICIENT)
            texts.append(text)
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

    if not attachments:
        check_text_sources(texts)
    prompt = build_prompt(artifact_type, parameters, "\n\n".join(source_parts))
    if artifact_type == "presentation":
        schema = contract(parameters.get("slide_limits"))
    elif artifact_type == "crossword":
        defaults = load_prompt_template("crossword")["defaults"]
        word_count = parameters.get("word_count", defaults["word_count"])
        schema = json.dumps(crossword_words_schema(word_count), ensure_ascii=False)
    else:
        schema_dict = json.loads(json.dumps(SCHEMAS[artifact_type]))
        schema_dict["properties"].pop("editor_state", None)
        if artifact_type == "infographic":
            schema_dict.pop("oneOf", None)
            schema_dict["properties"].pop("sections", None)
            schema_dict["required"] = ["type", "items"]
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

    messages = [{"role": "system", "content": prompt["system_prompt"] + "\nИспользуй математические знаки +, −, ·, :, =, ≠, ≤, ≥, ±, %, π, ∞. Умножение обозначай ·, деление — :.\nСхема JSON: " + schema},
                {"role": "user", "content": user_content}]
    patch = None
    async with httpx.AsyncClient(timeout=90) as client:
        for attempt in range(2):
            response = await client.post(CHAT_URL, headers={"Authorization": f"Bearer {key}"}, json={
                "model": MODEL, "messages": messages, "temperature": prompt["temperature"],
                "max_completion_tokens": 13500 if artifact_type == "presentation" else 5000,
            })
            response.raise_for_status()
            choice = response.json()["choices"][0]
            raw = (choice["message"].get("content") or "").strip()
            content = None
            try:
                if choice.get("finish_reason") == "length":
                    raise ValueError("Сократи ответ")
                parsed = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw))
                if isinstance(parsed, dict) and parsed.get("error") in WARNINGS:
                    raise SourceIssue(WARNINGS[parsed["error"]])
                if patch:
                    content, field, index = patch
                    content[field][index] = parsed
                else:
                    content = parsed
                if artifact_type == "crossword":
                    content = build_crossword(content, word_count)
                if artifact_type == "presentation":
                    check_deck(content, limits=parameters.get("slide_limits"), generated=True)
                    if "editor_state" in content:
                        raise ValueError("Не возвращай editor_state")
                if artifact_type == "infographic" and isinstance(content, dict) and ("sections" in content or "editor_state" in content):
                    raise ValueError("Верни type и items без sections и editor_state")
                validate_content(artifact_type, content)
                if artifact_type == "infographic" and content.get("type") in ("bars", "pie") and not attachments:
                    normalize = lambda value: " ".join(value.split())
                    sources = [normalize(t) for t in texts]
                    if any(not any(normalize(item["evidence"]) in t for t in sources) for item in content["items"]):
                        raise ValueError("Нет цитаты в выбранном источнике. Выбери качественный тип без чисел.")
                check(artifact_type, content, parameters.get("duration_minutes", 45))
                if artifact_type == "quiz":
                    balance_answer_positions(content)
                    check(artifact_type, content)
                return normalize_generated_math(content)
            except (HTTPException, ValueError, KeyError, TypeError, IndexError) as exc:
                if attempt:
                    raise SourceIssue(FAILED) from exc
                reason = str(getattr(exc, "detail", exc))[:450]
                path = re.search(r"\b(questions|slides|sections|cards|tasks|stages)\.(\d+)", reason)
                instruction = "Верни исправленный объект целиком по схеме."
                if artifact_type != "presentation" and path and isinstance(content, dict):
                    field, index = path[1], int(path[2])
                    if isinstance(content.get(field), list) and index < len(content[field]):
                        patch = content, field, index
                        instruction = f"Верни только объект элемента {field}.{index} без массива и обёртки."
                messages.extend([{"role": "assistant", "content": raw},
                                 {"role": "user", "content": f"Исправь ошибку: {reason}. {instruction}"}])
