from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.generation_job import GenerationJob
from app.models.project import Project
from app.models.topic_folder import TopicFolder
from app.models.source_material import SourceMaterial
from app.repositories.projects import get_default, get_owned
from app.services.file_deletion import detach_deletion_sources, queue_file_deletion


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


async def delete_project(
    db: AsyncSession, project_id: UUID, user_id: UUID, *, with_contents: bool = False
) -> None:
    project = await require_owned(db, project_id, user_id, lock=True)
    if not with_contents:
        if project.is_default:
            raise HTTPException(status_code=409, detail="Default project cannot be deleted")
        for model in (SourceMaterial, Artifact, GenerationJob):
            count = await db.scalar(
                select(func.count()).select_from(model).where(model.project_id == project_id)
            )
            if count:
                raise HTTPException(status_code=409, detail="Project is not empty")
        await db.delete(project)
        await db.commit()
        return

    materials = list(await db.scalars(
        select(SourceMaterial)
        .where(SourceMaterial.project_id == project_id, SourceMaterial.user_id == user_id)
        .order_by(SourceMaterial.id)
        .with_for_update()
    ))
    await detach_deletion_sources(db, [material.id for material in materials], project_id=project_id)

    await db.execute(delete(GenerationJob).where(GenerationJob.project_id == project_id))
    await db.execute(delete(Artifact).where(Artifact.project_id == project_id))
    for material in materials:
        queue_file_deletion(db, material.file_path)
        await db.delete(material)
    await db.flush()

    was_default = project.is_default
    class_folder_id = project.class_folder_id
    await db.delete(project)
    if was_default:
        await db.flush()
        replacement = Project(user_id=user_id, class_folder_id=class_folder_id, name="Без названия", is_default=True)
        db.add(replacement)
        await db.flush()
        db.add(TopicFolder(user_id=user_id, project_id=replacement.id, name="Общие материалы", is_default=True))
    await db.commit()
