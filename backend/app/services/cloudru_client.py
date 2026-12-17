import base64
import json
import os
from collections.abc import Sequence
from pathlib import PurePosixPath

import httpx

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
    if artifact_type == "crossword":
        defaults = load_prompt_template("crossword")["defaults"]
        word_count = parameters.get("word_count", defaults["word_count"])
        schema = json.dumps(crossword_words_schema(word_count), ensure_ascii=False)
    else:
        schema_dict = json.loads(json.dumps(SCHEMAS[artifact_type]))
        schema_dict["properties"].pop("editor_state", None)
        if artifact_type == "lesson_plan":
            schema_dict["required"].append("recommended_materials")
            stage_properties = schema_dict["properties"]["stages"]["items"]["properties"]
            stage_properties.pop("start_minute", None)
            stage_properties.pop("end_minute", None)
        schema = json.dumps(schema_dict, ensure_ascii=False)

    user_content = prompt["user_prompt"]
    if attachments:
        user_content = [*attachments, {"type": "text", "text": user_content}]

    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            CHAT_URL,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": prompt["system_prompt"] + "\nСхема JSON: " + schema,
                    },
                    {"role": "user", "content": user_content},
                ],
                "temperature": prompt["temperature"],
                "max_completion_tokens": 3500 if artifact_type in {"lesson_plan", "fill_in_the_blank"} else 2000,
            },
        )
        response.raise_for_status()

    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise ValueError("Ответ Cloud.ru оборвался на лимите токенов")

    raw = (choice["message"].get("content") or "").strip()
    if not raw:
        raise ValueError("Cloud.ru вернул пустой текст ответа")

    lines = raw.splitlines()
    if (
        len(lines) >= 3
        and lines[0].strip().lower() in {"```json", "```"}
        and lines[-1].strip() == "```"
    ):
        raw = "\n".join(lines[1:-1])

    content = json.loads(raw)
    if artifact_type == "crossword":
        content = build_crossword(content, word_count)
    validate_content(artifact_type, content)
    if artifact_type == "quiz":
        balance_answer_positions(content)
    return content
