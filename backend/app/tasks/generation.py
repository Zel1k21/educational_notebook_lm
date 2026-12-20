import asyncio
import json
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
from app.services.math_curriculum import source_grade_warnings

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
                    cloudru = os.getenv("GENERATION_PROVIDER", "test") == "cloudru"
                    files = None
                    if cloudru:
                        from app.services.cloudru_client import generate_artifact

                        files = await read_project_files(materials)
                        curriculum_context = job.parameters.get("curriculum_context", {})
                        warnings = source_grade_warnings(files, curriculum_context.get("grade"))
                        if warnings:
                            parameters = {**job.parameters, "curriculum_context": {**curriculum_context, "source_warnings": warnings}}
                            job.parameters = parameters
                            await db.commit()
                        content = await generate_artifact(job.type, job.parameters, files=files)
                    else:
                        content = await provider.generate(job.type, titles, job.parameters)
                    validate_content(job.type, content)
                    generated = [(job.type, content)]
                    if job.type == "lesson_plan":
                        recommendations = content.get("recommended_materials")
                        if recommendations is None or len(recommendations) != 2:
                            raise ValueError("Lesson plan must recommend exactly two materials")
                        duration = int(job.parameters.get("duration_minutes", 45))
                        stages = content["stages"]
                        remaining = duration - sum(stage["duration_minutes"] for stage in stages[:-1])
                        if remaining < 1:
                            raise ValueError("Lesson plan stages exceed the lesson duration")
                        stages[-1]["duration_minutes"] = remaining
                        minute = 0
                        for stage in stages:
                            stage["start_minute"] = minute
                            minute += stage["duration_minutes"]
                            stage["end_minute"] = minute
                        validate_content("lesson_plan", content)
                        brief = "Согласуй материал с этапами и целями плана урока. Факты бери только из выбранных материалов учителя. План: " + json.dumps(content, ensure_ascii=False)
                        extras = [item["type"] for item in recommendations]
                        if "presentation" in extras:
                            raise ValueError("Presentation is already included in every lesson")
                        for kind in ["presentation", *extras]:
                            if cloudru:
                                companion = await generate_artifact(kind, job.parameters, files=files, lesson_plan_brief=brief)
                            else:
                                companion = await provider.generate(kind, titles, job.parameters)
                            validate_content(kind, companion)
                            generated.append((kind, companion))

                    locked_job = await db.scalar(select(GenerationJob).where(GenerationJob.id == job_id).with_for_update())
                    if locked_job is None or locked_job.artifact_id is not None or locked_job.status == "completed":
                        return
                    labels = {
                        "quiz": "Тест", "presentation": "Презентация", "infographic": "Инфографика",
                        "notes": "Конспект", "flashcards": "Карточки", "crossword": "Кроссворд",
                        "lesson_plan": "План урока", "fill_in_the_blank": "Задания с пропусками",
                    }
                    topic = str(job.parameters.get("topic") or "").strip()
                    if not topic or topic.lower() in {"без названия", "новая папка", "определи по материалу"}:
                        topic = titles[0]
                    if job.type == "lesson_plan" and content.get("title"):
                        topic = content["title"]
                    artifacts = []
                    for kind, generated_content in generated:
                        artifact_title = f"{labels[kind]}: {topic}"[:255]
                        artifact = Artifact(user_id=job.user_id, project_id=job.project_id, topic_folder_id=job.topic_folder_id, title=artifact_title, type=kind, content=generated_content)
                        db.add(artifact)
                        artifacts.append(artifact)
                    await db.flush()
                    locked_job.artifact_id = artifacts[0].id
                    locked_job.result_artifact_ids = [str(artifact.id) for artifact in artifacts]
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
