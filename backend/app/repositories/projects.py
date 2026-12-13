from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project


async def get_owned(db: AsyncSession, project_id: UUID, user_id: UUID, *, lock: bool = False) -> Project | None:
    statement = select(Project).where(Project.id == project_id, Project.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    return await db.scalar(statement)


async def get_default(db: AsyncSession, user_id: UUID) -> Project | None:
    return await db.scalar(select(Project).where(Project.user_id == user_id, Project.is_default.is_(True)))


async def list_owned(db: AsyncSession, user_id: UUID, limit: int, offset: int) -> tuple[list[Project], int]:
    total = await db.scalar(select(func.count()).select_from(Project).where(Project.user_id == user_id))
    rows = await db.scalars(select(Project).where(Project.user_id == user_id).order_by(Project.is_default.desc(), Project.created_at, Project.id).limit(limit).offset(offset))
    return list(rows), total or 0
