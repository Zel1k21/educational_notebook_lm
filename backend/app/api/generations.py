from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from kombu.exceptions import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.repositories.generations import list_owned, source_ids
from app.schemas.generations import GenerationCreate, GenerationList, GenerationResponse
from app.services.generation_jobs import create_job, mark_enqueue_failed, require_owned, to_response
from app.tasks.generation import run_generation
from app.services.projects import require_owned as require_project
from app.services.folders import require_topic

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("", response_model=GenerationResponse, status_code=status.HTTP_201_CREATED)
async def create(data: GenerationCreate, db: Db, user: CurrentUser) -> GenerationResponse:
    job = await create_job(db, user.id, data)
    try:
        run_generation.apply_async(args=[str(job.id)], task_id=str(job.id))
    except OperationalError:
        await mark_enqueue_failed(db, job)
        raise HTTPException(status_code=503, detail="Task queue unavailable") from None
    return await to_response(db, job)


@router.get("", response_model=GenerationList)
async def list_jobs(db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> GenerationList:
    if project_id is not None:
        await require_project(db, project_id, user.id)
    if topic_folder_id is not None and project_id is None:
        raise HTTPException(status_code=422, detail="project_id is required with topic_folder_id")
    if topic_folder_id is not None:
        await require_topic(db, topic_folder_id, project_id, user.id)
    jobs, total = await list_owned(db, user.id, limit, offset, project_id, topic_folder_id)
    sources = await source_ids(db, [job.id for job in jobs])
    return GenerationList(items=[GenerationResponse(
        id=job.id, user_id=job.user_id, project_id=job.project_id, topic_folder_id=job.topic_folder_id, artifact_id=job.artifact_id, result_artifact_ids=job.result_artifact_ids, type=job.type,
        source_material_ids=sources[job.id], parameters=job.parameters, status=job.status,
        error_message=job.error_message, created_at=job.created_at, completed_at=job.completed_at,
    ) for job in jobs], total=total, limit=limit, offset=offset)


@router.get("/{job_id}", response_model=GenerationResponse)
async def get_job(job_id: UUID, db: Db, user: CurrentUser) -> GenerationResponse:
    job = await require_owned(db, job_id, user.id)
    return await to_response(db, job)
