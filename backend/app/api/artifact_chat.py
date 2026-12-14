import base64
import json
import os
from pathlib import Path, PurePosixPath
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.teacher_chat import ChatRequest, CurrentUser, Db
from app.schemas.artifacts import ArtifactUpdate
from app.services.artifact_validation import SCHEMAS, validate_content
from app.services.artifacts import require_owned as require_artifact
from app.services.materials import ALLOWED_TYPES, require_owned as require_material
from app.services.project_files import read_project_files
from app.services.projects import require_owned as require_project


router = APIRouter()
PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "edit_artifact.json"
MIME_BY_EXT = {f".{kind}": mime for mime, kind in ALLOWED_TYPES.items()}
CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"


class ArtifactEditRequest(ChatRequest):
    source_material_ids: list[UUID] = Field(default_factory=list, max_length=4)


class ArtifactEditResponse(BaseModel):
    artifact_id: UUID
    reply: str
    artifact_update: ArtifactUpdate


@router.post("/{project_id}/artifacts/{artifact_id}/edit", response_model=ArtifactEditResponse)
async def edit_artifact_in_chat(
    project_id: UUID, artifact_id: UUID, data: ArtifactEditRequest, db: Db, user: CurrentUser
) -> ArtifactEditResponse:
    await require_project(db, project_id, user.id)
    artifact = await require_artifact(db, artifact_id, user.id)
    if artifact.project_id != project_id:
        raise HTTPException(404, "Артефакт не найден в этом проекте.")

    key = os.getenv("CLOUDRU_API_KEY")
    if not key:
        raise HTTPException(503, "ИИ-редактор пока недоступен.")

    materials = []
    for material_id in dict.fromkeys(data.source_material_ids):
        material = await require_material(db, material_id, user.id)
        if material.project_id != project_id:
            raise HTTPException(404, "Материал не найден в этом проекте.")
        materials.append(material)

    parts = []
    for filename, raw in await read_project_files(materials):
        extension = PurePosixPath(filename).suffix.lower()
        mime = MIME_BY_EXT.get(extension)
        if mime is None:
            raise HTTPException(415, "Формат файла не поддерживается.")
        if extension == ".txt":
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise HTTPException(422, "Текстовый файл должен быть в UTF-8.") from None
            parts.append({
                "type": "text",
                "text": json.dumps({"документ": filename, "текст": text}, ensure_ascii=False),
            })
        else:
            encoded = base64.b64encode(raw).decode("ascii")
            parts.append({
                "type": "file",
                "file": {"filename": filename, "file_data": f"data:{mime};base64,{encoded}"},
            })

    template = json.loads(PROMPT_PATH.read_text(encoding="utf-8"))
    schema = json.dumps(SCHEMAS[artifact.type], ensure_ascii=False)
    messages = [{"role": "system", "content": template["system_prompt"] + "\nСхема поля content: " + schema}]
    messages.extend(turn.model_dump() for turn in data.history)
    instruction = json.dumps({
        "instruction": data.message,
        "type": artifact.type,
        "title": artifact.title,
        "current_content": artifact.content,
        "source_text": data.source_text,
    }, ensure_ascii=False)
    parts.append({"type": "text", "text": instruction})
    messages.append({"role": "user", "content": parts if len(parts) > 1 else instruction})

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                CHAT_URL,
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": os.getenv("CLOUDRU_MODEL", "openai/gpt-6-luna"),
                    "messages": messages,
                    "max_completion_tokens": 8000,
                },
            )
            response.raise_for_status()
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("Incomplete artifact")
        raw = choice["message"]["content"].strip()
        lines = raw.splitlines()
        if len(lines) >= 3 and lines[0].strip().lower() in {"```", "```json"} and lines[-1].strip() == "```":
            raw = "\n".join(lines[1:-1])
        result = json.loads(raw)
        update = ArtifactUpdate(
            revision=artifact.revision, title=result["title"], content=result["content"]
        )
        validate_content(artifact.type, update.content)
    except httpx.TimeoutException:
        raise HTTPException(504, "Модель не ответила вовремя.") from None
    except (httpx.HTTPError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(502, "Не удалось получить правку в формате артефакта.") from None

    return ArtifactEditResponse(
        artifact_id=artifact.id, reply="Правка готова для просмотра.", artifact_update=update
    )
