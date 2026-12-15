import asyncio
import uuid
from contextlib import closing

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.publication import Publication
from app.services.folders import require_topic
from app.services.storage import PUBLICATION_BUCKET, storage

MAX_HTML_BYTES = 5 * 1024 * 1024


async def publish(db: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID, topic_id: uuid.UUID, document_key: str, html: str, is_private: bool) -> Publication:
    await require_topic(db, topic_id, project_id, user_id)
    data = html.encode("utf-8")
    if len(data) > MAX_HTML_BYTES:
        raise HTTPException(413, "Страница превышает лимит 5 МБ.")
    publication = await db.scalar(select(Publication).where(Publication.user_id == user_id, Publication.topic_folder_id == topic_id, Publication.document_key == document_key).with_for_update())
    if publication is None:
        publication = Publication(id=uuid.uuid4(), user_id=user_id, project_id=project_id, topic_folder_id=topic_id, document_key=document_key, token=uuid.uuid4(), file_path="")
        db.add(publication)
    elif publication.is_private != is_private:
        publication.token = uuid.uuid4()
    publication.is_private = is_private
    publication.file_path = f"{user_id}/{publication.id}.html"
    try:
        await storage.upload(publication.file_path, data, "text/html; charset=utf-8", PUBLICATION_BUCKET)
        await db.commit()
        await db.refresh(publication)
    except (BotoCoreError, ClientError, OSError):
        await db.rollback()
        raise HTTPException(503, "Не удалось сохранить страницу.") from None
    return publication


async def read(db: AsyncSession, token: uuid.UUID, user_id: uuid.UUID | None) -> bytes:
    publication = await db.scalar(select(Publication).where(Publication.token == token))
    if publication is None or (publication.is_private and publication.user_id != user_id):
        raise HTTPException(404, "Страница не найдена.")
    try:
        response = await asyncio.to_thread(storage.client.get_object, Bucket=PUBLICATION_BUCKET, Key=publication.file_path)
        with closing(response["Body"]) as body:
            return await asyncio.to_thread(body.read)
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(503, "Не удалось открыть страницу.") from None
