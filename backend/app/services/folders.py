from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.class_folder import ClassFolder
from app.models.topic_folder import TopicFolder


async def require_class(db: AsyncSession, class_id: UUID, user_id: UUID) -> ClassFolder:
    folder = await db.scalar(select(ClassFolder).where(ClassFolder.id == class_id, ClassFolder.user_id == user_id))
    if folder is None:
        raise HTTPException(status_code=404, detail="Class folder not found")
    return folder


async def resolve_class_id(db: AsyncSession, user_id: UUID, class_id: UUID | None) -> UUID:
    if class_id is not None:
        return (await require_class(db, class_id, user_id)).id
    folder = await db.scalar(select(ClassFolder).where(ClassFolder.user_id == user_id, ClassFolder.is_default.is_(True)))
    if folder is None:
        raise HTTPException(status_code=500, detail="Default class folder is missing")
    return folder.id


async def require_topic(db: AsyncSession, topic_id: UUID, project_id: UUID, user_id: UUID) -> TopicFolder:
    folder = await db.scalar(select(TopicFolder).where(TopicFolder.id == topic_id, TopicFolder.project_id == project_id, TopicFolder.user_id == user_id))
    if folder is None:
        raise HTTPException(status_code=404, detail="Topic folder not found")
    return folder


async def resolve_topic_id(db: AsyncSession, user_id: UUID, project_id: UUID, topic_id: UUID | None) -> UUID:
    if topic_id is not None:
        return (await require_topic(db, topic_id, project_id, user_id)).id
    folders = list(await db.scalars(select(TopicFolder).where(TopicFolder.project_id == project_id, TopicFolder.user_id == user_id).limit(2)))
    if not folders:
        raise HTTPException(status_code=422, detail="Сначала создайте тему")
    if len(folders) > 1:
        raise HTTPException(status_code=422, detail="Укажите тему")
    return folders[0].id
