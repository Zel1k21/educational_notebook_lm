from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.generation_job import GenerationJob, GenerationJobSource
from app.models.pending_file_deletion import PendingFileDeletion
from app.services.storage import PUBLICATION_BUCKET, SOURCE_BUCKET


async def detach_deletion_sources(
    db: AsyncSession, material_ids: list[UUID], *, project_id: UUID | None = None
) -> None:
    linked_jobs = select(GenerationJobSource.job_id).where(
        GenerationJobSource.source_material_id.in_(material_ids)
    )
    condition = GenerationJob.id.in_(linked_jobs)
    if project_id is not None:
        condition = or_(condition, GenerationJob.project_id == project_id)
    jobs = await db.scalars(
        select(GenerationJob).where(condition).order_by(GenerationJob.id).with_for_update()
    )
    if any(job.status in {"queued", "processing"} for job in jobs):
        raise HTTPException(409, "Дождитесь окончания генерации перед удалением.")
    if material_ids:
        await db.execute(
            delete(GenerationJobSource).where(
                GenerationJobSource.source_material_id.in_(material_ids)
            )
        )


def queue_file_deletion(db: AsyncSession, file_path: str, bucket: str = SOURCE_BUCKET) -> None:
    queued_path = f"{PUBLICATION_BUCKET}:{file_path}" if bucket == PUBLICATION_BUCKET else file_path
    db.add(PendingFileDeletion(file_path=queued_path))
