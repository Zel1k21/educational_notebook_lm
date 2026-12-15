from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.generation_job import GenerationJob, GenerationJobSource


async def get_owned(db: AsyncSession, job_id: UUID, user_id: UUID) -> GenerationJob | None:
    return await db.scalar(select(GenerationJob).where(GenerationJob.id == job_id, GenerationJob.user_id == user_id))


async def list_owned(db: AsyncSession, user_id: UUID, limit: int, offset: int, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> tuple[list[GenerationJob], int]:
    condition = [GenerationJob.user_id == user_id]
    if project_id is not None:
        condition.append(GenerationJob.project_id == project_id)
    if topic_folder_id is not None:
        condition.append(GenerationJob.topic_folder_id == topic_folder_id)
    total = await db.scalar(select(func.count()).select_from(GenerationJob).where(*condition))
    result = await db.scalars(select(GenerationJob).where(*condition).order_by(GenerationJob.created_at.desc(), GenerationJob.id.desc()).limit(limit).offset(offset))
    return list(result), total or 0


async def source_ids(db: AsyncSession, job_ids: list[UUID]) -> dict[UUID, list[UUID]]:
    result = {job_id: [] for job_id in job_ids}
    if job_ids:
        rows = await db.execute(select(GenerationJobSource.job_id, GenerationJobSource.source_material_id).where(GenerationJobSource.job_id.in_(job_ids)))
        for job_id, material_id in rows:
            result[job_id].append(material_id)
    return result
