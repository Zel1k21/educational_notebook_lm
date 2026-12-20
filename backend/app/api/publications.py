import json
import re
import uuid
from typing import Annotated
from urllib.parse import unquote

import jwt
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import decode_access_token
from app.models.class_folder import ClassFolder
from app.models.publication import Publication, Solution
from app.models.project import Project
from app.models.user import User
from app.services.publications import publish, read

router = APIRouter()


class PublishRequest(BaseModel):
    project_id: uuid.UUID
    topic_folder_id: uuid.UUID
    document_key: str = Field(min_length=1, max_length=100)
    html: str = Field(min_length=1, max_length=6_000_000)
    is_private: bool = False


@router.post("")
async def create(data: PublishRequest, db: Annotated[AsyncSession, Depends(get_db)], user: Annotated[User, Depends(get_current_user)]) -> dict[str, str]:
    item = await publish(db, user.id, data.project_id, data.topic_folder_id, data.document_key, data.html, data.is_private)
    return {"token": str(item.token)}


async def lesson_grade(db: AsyncSession, token: uuid.UUID) -> str:
    name = await db.scalar(
        select(ClassFolder.name)
        .join(Project, Project.class_folder_id == ClassFolder.id)
        .join(Publication, Publication.project_id == Project.id)
        .where(Publication.token == token)
    )
    number = re.search(r"[0-9]+", name or "")
    return number.group() if number else ""


@router.get("/{token}/file")
async def file(token: uuid.UUID, db: Annotated[AsyncSession, Depends(get_db)], authorization: Annotated[str | None, Header()] = None) -> Response:
    user_id = None
    if authorization and authorization.startswith("Bearer "):
        try:
            user_id = decode_access_token(authorization[7:])
        except (jwt.PyJWTError, ValueError, TypeError):
            pass
    content = await read(db, token, user_id)
    return Response(content, media_type="text/html", headers={"X-Lesson-Grade": await lesson_grade(db, token), "Content-Security-Policy": "sandbox allow-scripts", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


class Submission(BaseModel):
    attempt: uuid.UUID
    surname: str = Field(min_length=1, max_length=80, pattern=r"\S")
    first: str = Field(min_length=1, max_length=80, pattern=r"\S")
    grade: str = Field(min_length=1, max_length=20, pattern=r"\S")
    answers: list[list[str]] = Field(min_length=1, max_length=2000)
    version: uuid.UUID


def check_work(html: bytes, data: Submission, fallback_grade: str = ""):
    try:
        header, _, _ = html.partition(b"-->")
        if not header.startswith(b"<!--assignment:"):
            raise ValueError
        spec = json.loads(unquote(header[len(b"<!--assignment:"):].decode()))
        keys = spec["keys"]
        grade = spec.get("gradeNumber") or fallback_grade
        if grade and data.grade not in {f"{grade}{letter}" for letter in "АБВ"}:
            raise HTTPException(422, "Класс не соответствует заданию.")
        if str(data.version) != spec["version"] or len(keys) != len(data.answers):
            raise ValueError

        def normal(row):
            values = [s.strip().lower() for s in row]
            if spec["kind"] == "fill-in-the-blank":
                return [s.replace("ё", "е") for s in values]
            return values

        score = sum(normal(key) == normal(answer) for key, answer in zip(keys, data.answers))
        return spec["title"][:255], score
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(409, "Задание изменилось. Откройте ссылку заново.") from None


# Downloaded HTML uses an opaque file origin. Only the submission route
# accepts cross-origin JSON, without credentials or read access to results.
@router.options("/{token}/solutions")
async def preflight(token: uuid.UUID):
    return Response(status_code=204, headers={
        "Access-Control-Allow-Origin": "null",
        "Access-Control-Allow-Methods": "POST",
        "Access-Control-Allow-Headers": "Content-Type",
    })


@router.post("/{token}/solutions")
async def submit(token: uuid.UUID, data: Submission, db: Annotated[AsyncSession, Depends(get_db)],
                 authorization: Annotated[str | None, Header()] = None):
    answers = json.dumps(data.answers, ensure_ascii=False)
    if len(answers) > 100000:
        raise HTTPException(413, "Слишком длинный ответ.")
    item = await db.scalar(select(Publication).where(Publication.token == token))
    if item is None:
        raise HTTPException(404, "Задание недоступно.")
    user_id = None
    if item.is_private and authorization and authorization.startswith("Bearer "):
        try:
            user_id = decode_access_token(authorization[7:])
        except (jwt.PyJWTError, ValueError, TypeError):
            pass
    title, score = check_work(await read(db, token, user_id), data, await lesson_grade(db, token))
    await db.execute(insert(Solution).values(
        id=data.attempt, publication_id=item.id, title=title,
        student=f"{data.surname.strip()} {data.first.strip()}", grade=data.grade.strip(),
        answers=answers, score=score, total=len(data.answers),
    ).on_conflict_do_nothing(index_elements=["id"]))
    await db.commit()
    return Response(status_code=204, headers={"Access-Control-Allow-Origin": "null"})


@router.get("/solutions")
async def solutions(db: Annotated[AsyncSession, Depends(get_db)], user: Annotated[User, Depends(get_current_user)]):
    rows = await db.execute(
        select(Solution.student, Solution.grade, Project.name.label("subject"),
               Solution.title, Solution.score, Solution.total, Solution.created_at)
        .join(Publication, Solution.publication_id == Publication.id)
        .join(Project, Publication.project_id == Project.id)
        .where(Publication.user_id == user.id)
        .order_by(Solution.created_at.desc())
    )
    return rows.mappings().all()
