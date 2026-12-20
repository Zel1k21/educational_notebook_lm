import asyncio
import base64
import json
import os
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.materials import ALLOWED_TYPES, require_owned as require_material
from app.services.projects import require_owned as require_project
from app.services.storage import SOURCE_BUCKET, storage


router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
ChatText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)
]

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "teacher_chat.json"
CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"
MIME_BY_TYPE = {kind: mime for mime, kind in ALLOWED_TYPES.items()}


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: ChatText


class ChatRequest(BaseModel):
    message: ChatText
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)
    source_text: str = Field(default="", max_length=30000)
    source_material_ids: list[UUID] = Field(default_factory=list, max_length=4)
    topic_folder_id: UUID | None = None


class ChatResponse(BaseModel):
    reply: str


def _read_material(file_path: str, limit: int) -> bytes:
    response = storage.client.get_object(Bucket=SOURCE_BUCKET, Key=file_path)
    with closing(response["Body"]) as body:
        return body.read(limit + 1)


async def _material_parts(
    db: AsyncSession, user_id: UUID, project_id: UUID, material_ids: list[UUID]
) -> list[dict]:
    materials = []
    limit = settings.max_upload_bytes
    for material_id in dict.fromkeys(material_ids):
        material = await require_material(db, material_id, user_id)
        if material.project_id != project_id:
            raise HTTPException(status_code=404, detail="Материал не найден в этом проекте.")
        if material.file_type not in MIME_BY_TYPE:
            raise HTTPException(status_code=415, detail="Формат материала не поддерживается.")
        if material.file_size > limit:
            raise HTTPException(status_code=413, detail="Один из выбранных файлов превышает лимит размера.")
        materials.append(material)

    parts = []
    for material in materials:
        try:
            data = await asyncio.to_thread(_read_material, material.file_path, limit)
        except (BotoCoreError, ClientError, OSError):
            raise HTTPException(status_code=503, detail="Не удалось прочитать материал.") from None
        if len(data) > limit:
            raise HTTPException(status_code=413, detail="Один из выбранных файлов превышает лимит размера.")

        if material.file_type == "txt":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise HTTPException(
                    status_code=422, detail="Текстовый файл должен быть в UTF-8."
                ) from None
            parts.append({
                "type": "text",
                "text": json.dumps(
                    {"документ": material.original_filename, "текст": text},
                    ensure_ascii=False,
                ),
            })
        elif material.file_type in {"png", "jpg", "webp"}:
            mime = MIME_BY_TYPE[material.file_type]
            encoded = base64.b64encode(data).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
        else:
            mime = MIME_BY_TYPE[material.file_type]
            encoded = base64.b64encode(data).decode("ascii")
            parts.append({
                "type": "file",
                "file": {
                    "filename": material.original_filename,
                    "file_data": f"data:{mime};base64,{encoded}",
                },
            })
    return parts


@router.post("/{project_id}/chat", response_model=ChatResponse)
async def teacher_chat(
    project_id: UUID, data: ChatRequest, db: Db, user: CurrentUser
) -> ChatResponse:
    await require_project(db, project_id, user.id)
    if data.topic_folder_id is not None:
        from app.services.folders import require_topic
        await require_topic(db, data.topic_folder_id, project_id, user.id)

    key = os.getenv("CLOUDRU_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Чат пока недоступен.")

    template = json.loads(PROMPT_PATH.read_text(encoding="utf-8"))
    messages = [{"role": "system", "content": template["system_prompt"]}]
    if data.topic_folder_id is not None:
        from app.services.math_curriculum import build_curriculum_context
        curriculum_context = await build_curriculum_context(db, project_id, data.topic_folder_id)
        messages[0]["content"] += "\nМатериалы учителя определяют факты; curriculum_context задаёт педагогические ориентиры и границы сложности. Не заявляй о соответствии ФРП при match_status=unmatched. Не переходи к программе следующего класса."
    else:
        curriculum_context = None
    messages.extend(turn.model_dump() for turn in data.history)

    question = data.message
    if data.source_text.strip() or curriculum_context:
        question = json.dumps(
            {"вопрос": data.message, "материал учителя": data.source_text, "curriculum_context": curriculum_context},
            ensure_ascii=False,
        )

    parts = await _material_parts(db, user.id, project_id, data.source_material_ids)
    user_content = [*parts, {"type": "text", "text": question}] if parts else question
    messages.append({"role": "user", "content": user_content})

    payload = {
        "model": os.getenv("CLOUDRU_MODEL", "openai/gpt-6-luna"),
        "messages": messages,
        "max_completion_tokens": 1200,
    }
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                CHAT_URL,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
            response.raise_for_status()
        choice = response.json()["choices"][0]
        reply = (choice["message"].get("content") or "").strip()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Модель не ответила вовремя.") from None
    except (httpx.HTTPError, ValueError, IndexError, KeyError, TypeError, AttributeError):
        raise HTTPException(status_code=502, detail="Модель не вернула ответ.") from None

    if not reply:
        raise HTTPException(status_code=502, detail="Модель вернула пустой ответ.")
    return ChatResponse(reply=reply)
