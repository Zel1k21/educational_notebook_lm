from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.source_material import SourceMaterial


async def get_owned(db: AsyncSession, material_id: UUID, user_id: UUID) -> SourceMaterial | None:
    return await db.scalar(select(SourceMaterial).where(SourceMaterial.id == material_id, SourceMaterial.user_id == user_id))


async def list_owned(db: AsyncSession, user_id: UUID, limit: int, offset: int) -> tuple[list[SourceMaterial], int]:
    total = await db.scalar(select(func.count()).select_from(SourceMaterial).where(SourceMaterial.user_id == user_id))
    result = await db.scalars(select(SourceMaterial).where(SourceMaterial.user_id == user_id).order_by(SourceMaterial.created_at.desc(), SourceMaterial.id.desc()).limit(limit).offset(offset))
    return list(result), total or 0
