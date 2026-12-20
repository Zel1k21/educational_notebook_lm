from app.services.generation_context import RULES, FORMAT, edit_parameters, prompt_data
from app.services.pedagogy import check, SourceIssue, INSUFFICIENT, WARNINGS
import base64
import asyncio
import json
import logging
import os
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.teacher_chat import ChatRequest, CurrentUser, Db
from app.schemas.artifacts import ArtifactUpdate
from app.services.presentation import contract, check_deck
from app.services.artifact_validation import SCHEMAS, validate_content
from app.services.artifacts import require_owned as require_artifact
from app.services.materials import ALLOWED_TYPES, require_owned as require_material
from app.services.project_files import read_project_files
from app.services.projects import require_owned as require_project


router = APIRouter()
logger = logging.getLogger(__name__)
PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "edit_artifact.json"
MIME_BY_EXT = {f".{kind}": mime for mime, kind in ALLOWED_TYPES.items()}
MIME_BY_EXT[".jpeg"] = "image/jpeg"
CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"


class ArtifactEditRequest(ChatRequest):
    source_material_ids: list[UUID] = Field(default_factory=list, max_length=4)
    mode: Literal["edit", "regenerate", "harder", "single_flashcard"] = "edit"
    target_index: int | None = Field(default=None, ge=0)


class ArtifactEditResponse(BaseModel):
    artifact_id: UUID
    reply: str
    artifact_update: ArtifactUpdate


def _main_texts(artifact_type: str, content: dict) -> list[str]:
    fields = {
        "quiz": ("questions", "question"),
        "flashcards": ("cards", "front"),
        "presentation": ("slides", "body"),
        "notes": ("sections", "body"),
        "infographic": ("sections", "text"),
        "crossword": ("clues", "clue"),
        "lesson_plan": ("stages", "activity"),
        "fill_in_the_blank": ("tasks", "text"),
    }
    if artifact_type == "infographic" and "items" in content:
        return [str(item).lower() for item in content["items"]]
    collection, field = fields[artifact_type]
    if artifact_type == "presentation":
        return [str(item.get("fields", item)).strip().lower() for item in content[collection]]
    return [str(item[field]).strip().lower() for item in content[collection]]


def _substantial_change(artifact_type: str, before: dict, after: dict, mode: str, target_index: int | None = None) -> bool:
    if mode == "single_flashcard":
        old_cards, new_cards = before["cards"], after["cards"]
        if target_index is None or len(old_cards) != len(new_cards) or target_index >= len(old_cards):
            return False
        if any(old != new for i, (old, new) in enumerate(zip(old_cards, new_cards)) if i != target_index):
            return False
        old, new = old_cards[target_index], new_cards[target_index]
        return old != new and SequenceMatcher(None, old["front"] + old["back"], new["front"] + new["back"]).ratio() < 0.82
    old = _main_texts(artifact_type, before)
    new = _main_texts(artifact_type, after)
    if not new or old == new:
        return False
    if mode == "edit":
        return True
    changed = sum(SequenceMatcher(None, a, b).ratio() < 0.82 for a, b in zip(old, new))
    changed += abs(len(old) - len(new))
    return changed >= max(1, (len(old) + 1) // 2)


@router.post("/{project_id}/artifacts/{artifact_id}/edit", response_model=ArtifactEditResponse)
async def edit_artifact_in_chat(
    project_id: UUID, artifact_id: UUID, data: ArtifactEditRequest, db: Db, user: CurrentUser
) -> ArtifactEditResponse:
    await require_project(db, project_id, user.id)
    artifact = await require_artifact(db, artifact_id, user.id)
    if artifact.project_id != project_id:
        raise HTTPException(404, "Артефакт не найден в этом проекте.")
    if data.mode == "single_flashcard" and (artifact.type != "flashcards" or data.target_index is None or data.target_index >= len(artifact.content["cards"])):
        raise HTTPException(422, "Выберите существующую карточку для замены.")

    key = os.getenv("CLOUDRU_API_KEY")
    if not key:
        raise HTTPException(503, "ИИ-редактор пока недоступен.")

    if not data.source_material_ids and not data.source_text.strip():
        raise HTTPException(422, INSUFFICIENT)
    params = await edit_parameters(db, artifact, data.source_material_ids)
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
        elif extension in {".png", ".jpg", ".jpeg", ".webp"}:
            encoded = base64.b64encode(raw).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
        else:
            encoded = base64.b64encode(raw).decode("ascii")
            parts.append({
                "type": "file",
                "file": {"filename": filename, "file_data": f"data:{mime};base64,{encoded}"},
            })

    template = json.loads(PROMPT_PATH.read_text(encoding="utf-8"))
    schema_dict = {**SCHEMAS[artifact.type], "properties": {key: value for key, value in SCHEMAS[artifact.type]["properties"].items() if key != "editor_state"}}
    single_card = data.mode == "single_flashcard"
    schema = json.dumps(
        {"front": "Новый вопрос", "back": "Новый ответ"} if single_card else schema_dict,
        ensure_ascii=False,
    )
    if artifact.type == "presentation":
        schema = contract() + " Сохраняй id неизменённых слайдов и их порядок."
    mode_instruction = {
        "edit": "",
        "regenerate": "Создай содержательно новую версию всего материала. Замени не менее половины основных вопросов, заданий или объяснений. Используй другие примеры и формулировки; сохранение прежнего текста недопустимо.",
        "harder": "Повышай сложность всего материала: добавь многошаговое рассуждение, сравнение или применение знаний в новой ситуации. Замени не менее половины основных заданий или объяснений более сложными. Простая перестановка слов недопустима.",
        "single_flashcard": "Создай одну новую карточку по теме и источникам. Верни только JSON с непустыми строками front и back. Вопрос и ответ должны существенно отличаться от исходной карточки.",
    }[data.mode]
    gap_instruction = "\nДля заданий с пропусками каждый ответ внутри [[...]] должен быть одним словом или целым числом без пробелов и знаков препинания. В каждом задании от 1 до 8 таких ответов, текст задания не короче 20 символов." if artifact.type == "fill_in_the_blank" else ""
    messages = [{"role": "system", "content": template["system_prompt"] + "\n" + RULES + FORMAT[artifact.type] + ' Сохрани длительность, форматы и этапы комплекта. Если невозможно, верни {"error":"insufficient"} или {"error":"conflict"}.' + "\n" + mode_instruction + gap_instruction + "\nНе возвращай поле editor_state. Схема поля content: " + schema}]
    messages.extend(turn.model_dump() for turn in data.history)
    instruction = json.dumps({
        **json.loads(prompt_data(artifact.type, params)),
        "instruction": data.message,
        "type": artifact.type,
        "title": artifact.title,
        "current_content": (
            {"card": artifact.content["cards"][data.target_index], "other_questions": [card["front"] for i, card in enumerate(artifact.content["cards"]) if i != data.target_index]}
            if single_card else {key: value for key, value in artifact.content.items() if key != "editor_state"}
        ),
        "mode": data.mode,
        "target_index": data.target_index,
        "source_text": data.source_text,
    }, ensure_ascii=False)
    parts.append({"type": "text", "text": instruction})
    messages.append({"role": "user", "content": parts if len(parts) > 1 else instruction})

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            for attempt in range(3):
                try:
                    response = await client.post(
                        CHAT_URL,
                        headers={"Authorization": f"Bearer {key}"},
                        json={
                            "model": os.getenv("CLOUDRU_MODEL", "openai/gpt-6-luna"),
                            "messages": messages,
                            "max_completion_tokens": 8000,
                        },
                    )
                except httpx.ConnectError:
                    if attempt == 2:
                        raise
                    await asyncio.sleep(attempt + 1)
                    continue
                response.raise_for_status()
                choice = response.json()["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise ValueError("Incomplete artifact")
                raw = choice["message"]["content"].strip()
                lines = raw.splitlines()
                if len(lines) >= 3 and lines[0].strip().lower() in {"```", "```json"} and lines[-1].strip() == "```":
                    raw = "\n".join(lines[1:-1])
                try:
                    result = json.loads(raw)
                    if isinstance(result, dict) and result.get("error") in WARNINGS:
                        raise SourceIssue(WARNINGS[result["error"]])
                    if single_card:
                        if set(result) != {"front", "back"} or not all(isinstance(result[key], str) and result[key].strip() for key in ("front", "back")):
                            raise ValueError("Ожидалась одна карточка с полями front и back")
                        content = {key: value for key, value in artifact.content.items() if key != "editor_state"}
                        content["cards"] = [card.copy() for card in content["cards"]]
                        content["cards"][data.target_index] = {key: result[key].strip() for key in ("front", "back")}
                        update = ArtifactUpdate(revision=artifact.revision, title=artifact.title, content=content)
                    else:
                        update = ArtifactUpdate(revision=artifact.revision, title=result["title"], content=result["content"])
                    if artifact.type == "presentation":
                        check_deck(update.content)
                        if "editor_state" in update.content:
                            raise ValueError("Не возвращай editor_state")
                    validate_content(artifact.type, update.content)
                    duration = None
                    if artifact.type == "lesson_plan":
                        duration = sum(s["duration_minutes"] for s in artifact.content["stages"])
                        for field in ("recommended_materials",):
                            if [m["type"] for m in artifact.content.get(field, [])] != [m["type"] for m in update.content.get(field, [])]:
                                raise ValueError("Сохрани исходные форматы комплекта и их порядок")
                    check(artifact.type, update.content, duration)
                    if not _substantial_change(artifact.type, artifact.content, update.content, data.mode, data.target_index):
                        raise ValueError("Основные части материала почти не изменились")
                except (ValueError, HTTPException, KeyError, TypeError, AttributeError) as exc:
                    if attempt == 2:
                        raise
                    detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
                    messages.append({"role": "assistant", "content": raw})
                    correction = (
                        "Верни только новый JSON-объект с полями front и back. Придумай другой вопрос с другим ответом."
                        if data.mode == "single_flashcard" else
                        "Для пропусков используй только отдельные слова или целые числа внутри [[...]], без пробелов и знаков."
                    )
                    messages.append({"role": "user", "content": f"Исправь предыдущий ответ: {detail}. {correction} Верни полный JSON по схеме."})
                    continue
                break
            else:
                raise ValueError("Model returned unchanged content")
    except SourceIssue as exc:
        raise HTTPException(422, str(exc)) from None
    except httpx.TimeoutException:
        raise HTTPException(504, "Модель не ответила вовремя.") from None
    except httpx.ConnectError:
        logger.warning("Artifact edit failed: AI service connection unavailable")
        raise HTTPException(503, "Нет соединения с ИИ-сервисом. Попробуйте ещё раз через минуту.") from None
    except (httpx.HTTPError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        logger.warning("Artifact edit failed: type=%s mode=%s reason=%s detail=%s", artifact.type, data.mode, type(exc).__name__, detail[:300])
        raise HTTPException(502, "Не удалось получить правку в формате артефакта.") from None

    return ArtifactEditResponse(
        artifact_id=artifact.id, reply="Правка готова для просмотра.", artifact_update=update
    )
