from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.generation_job import GenerationJob
from app.models.project import Project
from app.models.source_material import SourceMaterial
from app.repositories.projects import get_default, get_owned


async def require_owned(db: AsyncSession, project_id: UUID, user_id: UUID, *, lock: bool = False) -> Project:
    project = await get_owned(db, project_id, user_id, lock=lock)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


async def resolve_project_id(db: AsyncSession, user_id: UUID, project_id: UUID | None) -> UUID:
    if project_id is not None:
        return (await require_owned(db, project_id, user_id)).id
    project = await get_default(db, user_id)
    if project is None:
        raise HTTPException(status_code=500, detail="Default project is missing")
    return project.id


async def delete_project(db: AsyncSession, project_id: UUID, user_id: UUID) -> None:
    project = await require_owned(db, project_id, user_id, lock=True)
    if project.is_default:
        raise HTTPException(status_code=409, detail="Default project cannot be deleted")
    for model in (SourceMaterial, Artifact, GenerationJob):
        count = await db.scalar(select(func.count()).select_from(model).where(model.project_id == project_id))
        if count:
            raise HTTPException(status_code=409, detail="Project is not empty")
    await db.delete(project)
    await db.commit()
