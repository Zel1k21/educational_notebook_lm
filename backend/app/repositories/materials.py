from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.source_material import SourceMaterial


async def get_owned(db: AsyncSession, material_id: UUID, user_id: UUID) -> SourceMaterial | None:
    return await db.scalar(select(SourceMaterial).where(SourceMaterial.id == material_id, SourceMaterial.user_id == user_id))


async def list_owned(db: AsyncSession, user_id: UUID, limit: int, offset: int, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> tuple[list[SourceMaterial], int]:
    condition = [SourceMaterial.user_id == user_id]
    if project_id is not None:
        condition.append(SourceMaterial.project_id == project_id)
    if topic_folder_id is not None:
        condition.append(SourceMaterial.topic_folder_id == topic_folder_id)
    total = await db.scalar(select(func.count()).select_from(SourceMaterial).where(*condition))
    result = await db.scalars(select(SourceMaterial).where(*condition).order_by(SourceMaterial.created_at.desc(), SourceMaterial.id.desc()).limit(limit).offset(offset))
    return list(result), total or 0
