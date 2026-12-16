import asyncio
import logging
import os
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.celery_app import celery_app
from app.core.config import settings
from app.models.artifact import Artifact
from app.models.generation_job import GenerationJob, GenerationJobSource
from app.models.source_material import SourceMaterial
from app.services.artifact_validation import validate_content
from app.services.generation import provider
from app.services.project_files import read_project_files

logger = logging.getLogger(__name__)


async def process_generation(job_id: UUID) -> None:
    # Each Celery invocation owns its event loop and engine; no pooled asyncpg connection crosses loops.
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    lock_key = job_id.int & ((1 << 63) - 1)
    try:
        async with engine.connect() as lock_connection:
            acquired = await lock_connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key})
            if not acquired:
                return
            try:
                async with sessions() as db:
                    job = await db.get(GenerationJob, job_id)
                    if job is None or job.status == "completed" or job.artifact_id is not None or job.status == "failed":
                        return
                    job.status = "processing"
                    await db.commit()
                    rows = await db.execute(
                        select(SourceMaterial)
                        .join(GenerationJobSource, GenerationJobSource.source_material_id == SourceMaterial.id)
                        .where(GenerationJobSource.job_id == job_id)
                        .order_by(GenerationJobSource.source_material_id)
                    )
                    materials = list(rows.scalars())
                    if not materials:
                        raise ValueError("Job has no source materials")
                    if any(
                        material.user_id != job.user_id or material.project_id != job.project_id
                        for material in materials
                    ):
                        raise ValueError("Source material no longer belongs to the project")
                    titles = [material.title for material in materials]
                    if os.getenv("GENERATION_PROVIDER", "test") == "cloudru":
                        from app.services.cloudru_client import generate_artifact

                        files = await read_project_files(materials)
                        content = await generate_artifact(job.type, job.parameters, files=files)
                    else:
                        content = await provider.generate(job.type, titles, job.parameters)
                    validate_content(job.type, content)

                    locked_job = await db.scalar(select(GenerationJob).where(GenerationJob.id == job_id).with_for_update())
                    if locked_job is None or locked_job.artifact_id is not None or locked_job.status == "completed":
                        return
                    artifact_title = content.get("title") if job.type == "lesson_plan" else None
                    if not artifact_title:
                        label = "Задания с пропусками" if job.type == "fill_in_the_blank" else job.type.capitalize()
                        artifact_title = f"{label}: {titles[0]}"
                    artifact = Artifact(user_id=job.user_id, project_id=job.project_id, topic_folder_id=job.topic_folder_id, title=artifact_title, type=job.type, content=content)
                    db.add(artifact)
                    await db.flush()
                    locked_job.artifact_id = artifact.id
                    locked_job.status = "completed"
                    locked_job.completed_at = datetime.now(timezone.utc)
                    locked_job.error_message = None
                    await db.commit()
            except Exception:
                logger.exception("Generation failed for job %s", job_id)
                async with sessions() as db:
                    job = await db.scalar(select(GenerationJob).where(GenerationJob.id == job_id).with_for_update())
                    if job is not None and job.artifact_id is None and job.status != "completed":
                        job.status = "failed"
                        job.error_message = "Generation failed; check server logs"
                        job.completed_at = datetime.now(timezone.utc)
                        await db.commit()
            finally:
                await lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})
    finally:
        await engine.dispose()


@celery_app.task(name="app.tasks.generation.run_generation")
def run_generation(job_id: str) -> None:
    asyncio.run(process_generation(UUID(job_id)))
