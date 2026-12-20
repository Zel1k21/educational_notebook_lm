from datetime import datetime, timezone
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.generation_job import GenerationJob, GenerationJobSource
from app.models.source_material import SourceMaterial
from app.repositories.generations import get_owned, source_ids
from app.schemas.generations import GenerationCreate, GenerationResponse
from app.services.storage import storage
from app.services.projects import resolve_project_id
from app.services.folders import resolve_topic_id
from app.services.math_curriculum import build_curriculum_context


async def create_job(db: AsyncSession, user_id: UUID, data: GenerationCreate) -> GenerationJob:
    project_id = await resolve_project_id(db, user_id, data.project_id)
    topic_folder_id = await resolve_topic_id(db, user_id, project_id, data.topic_folder_id)
    rows = await db.scalars(select(SourceMaterial).where(SourceMaterial.id.in_(data.source_material_ids), SourceMaterial.user_id == user_id))
    materials = list(rows)
    if len(materials) != len(data.source_material_ids):
        raise HTTPException(status_code=404, detail="Source material not found")
    if any(material.project_id != project_id for material in materials):
        raise HTTPException(status_code=422, detail="Source materials must belong to the selected project")
    try:
        for material in materials:
            if not await storage.exists(material.file_path):
                raise HTTPException(status_code=409, detail="Source file is unavailable")
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(status_code=503, detail="File storage unavailable") from None
    curriculum_context = await build_curriculum_context(db, project_id, topic_folder_id)
    parameters = {**data.parameters, "curriculum_context": curriculum_context}
    job = GenerationJob(user_id=user_id, project_id=project_id, topic_folder_id=topic_folder_id, type=data.type, parameters=parameters, status="queued")
    db.add(job)
    await db.flush()
    db.add_all(GenerationJobSource(job_id=job.id, source_material_id=source_id) for source_id in data.source_material_ids)
    await db.commit()
    await db.refresh(job)
    return job


async def mark_enqueue_failed(db: AsyncSession, job: GenerationJob) -> None:
    job.status = "failed"
    job.error_message = "Task queue unavailable"
    job.completed_at = datetime.now(timezone.utc)
    await db.commit()


async def require_owned(db: AsyncSession, job_id: UUID, user_id: UUID) -> GenerationJob:
    job = await get_owned(db, job_id, user_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Generation job not found")
    return job


async def to_response(db: AsyncSession, job: GenerationJob) -> GenerationResponse:
    sources = await source_ids(db, [job.id])
    return GenerationResponse(
        id=job.id, user_id=job.user_id, project_id=job.project_id, topic_folder_id=job.topic_folder_id, artifact_id=job.artifact_id, result_artifact_ids=job.result_artifact_ids, type=job.type,
        source_material_ids=sources[job.id], parameters=job.parameters, status=job.status,
        error_message=job.error_message, created_at=job.created_at, completed_at=job.completed_at,
    )
