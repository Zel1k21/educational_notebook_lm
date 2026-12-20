import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.class_folder import ClassFolder
from app.models.project import Project
from app.models.topic_folder import TopicFolder
from app.models.source_material import SourceMaterial
from app.models.artifact import Artifact
from app.models.generation_job import GenerationJob
from app.models.publication import Publication
from app.models.user import User
from app.schemas.folders import ClassFolderList, ClassFolderResponse, FolderName, TopicFolderCreate, TopicFolderList, TopicFolderResponse, WorkspaceResponse, WorkspaceUpdate
from app.services.math_curriculum import topic_ids
from app.services.folders import require_class, require_topic
from app.services.projects import delete_project, require_owned as require_project
from app.services.file_deletion import detach_deletion_sources, queue_file_deletion
from app.services.storage import PUBLICATION_BUCKET

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("/classes", response_model=ClassFolderList)
async def list_classes(db: Db, user: CurrentUser) -> ClassFolderList:
    items = list(await db.scalars(select(ClassFolder).where(ClassFolder.user_id == user.id).order_by(ClassFolder.is_default.desc(), ClassFolder.name, ClassFolder.id)))
    return ClassFolderList(items=items, total=len(items))


@router.post("/classes", response_model=ClassFolderResponse, status_code=status.HTTP_201_CREATED)
async def create_class(data: FolderName, db: Db, user: CurrentUser) -> ClassFolderResponse:
    folder = ClassFolder(user_id=user.id, name=data.name)
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder


@router.patch("/classes/{class_id}", response_model=ClassFolderResponse)
async def rename_class(class_id: UUID, data: FolderName, db: Db, user: CurrentUser) -> ClassFolderResponse:
    folder = await require_class(db, class_id, user.id)
    folder.name = data.name
    await db.commit()
    await db.refresh(folder)
    return folder


@router.delete("/classes/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_class(class_id: UUID, db: Db, user: CurrentUser, with_contents: bool = False) -> None:
    folder = await require_class(db, class_id, user.id)
    projects = list(await db.scalars(select(Project).where(Project.class_folder_id == class_id, Project.user_id == user.id).order_by(Project.id)))
    if not with_contents and (folder.is_default or projects):
        raise HTTPException(status_code=409, detail="Class folder is not empty or is the default")
    if with_contents:
        had_default_project = any(project.is_default for project in projects)
        for project in projects:
            await delete_project(db, project.id, user.id, with_contents=True, commit=False, replace_default=False)
        await db.flush()
    await db.delete(folder)
    await db.flush()
    replacement_class_id = None
    if with_contents and folder.is_default:
        replacement = ClassFolder(user_id=user.id, name="Без класса", is_default=True)
        db.add(replacement)
        await db.flush()
        replacement_class_id = replacement.id
    if with_contents and had_default_project:
        default_class_id = replacement_class_id or (await db.scalar(select(ClassFolder.id).where(ClassFolder.user_id == user.id, ClassFolder.is_default.is_(True))))
        db.add(Project(user_id=user.id, class_folder_id=default_class_id, name="Без названия", is_default=True))
    await db.commit()


@router.get("/projects/{project_id}/topics", response_model=TopicFolderList)
async def list_topics(project_id: UUID, db: Db, user: CurrentUser) -> TopicFolderList:
    await require_project(db, project_id, user.id)
    items = list(await db.scalars(select(TopicFolder).where(TopicFolder.project_id == project_id).order_by(TopicFolder.created_at.desc(), TopicFolder.id.desc())))
    return TopicFolderList(items=items, total=len(items))


@router.post("/projects/{project_id}/topics", response_model=TopicFolderResponse, status_code=status.HTTP_201_CREATED)
async def create_topic(project_id: UUID, data: TopicFolderCreate, db: Db, user: CurrentUser) -> TopicFolderResponse:
    await require_project(db, project_id, user.id)
    if data.curriculum_topic_id and data.curriculum_topic_id not in topic_ids():
        raise HTTPException(422, "Тема программы не найдена.")
    folder = TopicFolder(user_id=user.id, project_id=project_id, name=data.name, curriculum_topic_id=data.curriculum_topic_id)
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder


@router.patch("/projects/{project_id}/topics/{topic_id}", response_model=TopicFolderResponse)
async def rename_topic(project_id: UUID, topic_id: UUID, data: FolderName, db: Db, user: CurrentUser) -> TopicFolderResponse:
    await require_project(db, project_id, user.id)
    folder = await require_topic(db, topic_id, project_id, user.id)
    folder.name = data.name
    await db.commit()
    await db.refresh(folder)
    return folder


@router.delete("/projects/{project_id}/topics/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_topic(project_id: UUID, topic_id: UUID, db: Db, user: CurrentUser, with_contents: bool = False) -> None:
    await require_project(db, project_id, user.id)
    folder = await require_topic(db, topic_id, project_id, user.id)
    if folder.is_default and not with_contents:
        raise HTTPException(status_code=409, detail="Default topic cannot be deleted")
    if with_contents:
        jobs = list(await db.scalars(select(GenerationJob).where(GenerationJob.topic_folder_id == topic_id).with_for_update()))
        if any(job.status in {"queued", "processing"} for job in jobs):
            raise HTTPException(status_code=409, detail="Дождитесь окончания генерации перед удалением.")
        materials = list(await db.scalars(select(SourceMaterial).where(SourceMaterial.topic_folder_id == topic_id).with_for_update()))
        await detach_deletion_sources(db, [material.id for material in materials])
        publications = list(await db.scalars(select(Publication).where(Publication.topic_folder_id == topic_id)))
        for publication in publications:
            queue_file_deletion(db, publication.file_path, PUBLICATION_BUCKET)
        await db.execute(delete(GenerationJob).where(GenerationJob.topic_folder_id == topic_id))
        await db.execute(delete(Artifact).where(Artifact.topic_folder_id == topic_id))
        for material in materials:
            queue_file_deletion(db, material.file_path)
            await db.delete(material)
        await db.flush()
        await db.delete(folder)
        await db.commit()
        return
    if folder.workspace_state and folder.workspace_state.get("documents"):
        raise HTTPException(status_code=409, detail="Topic folder is not empty")
    for model in (SourceMaterial, Artifact, GenerationJob):
        if await db.scalar(select(func.count()).select_from(model).where(model.topic_folder_id == topic_id)):
            raise HTTPException(status_code=409, detail="Topic folder is not empty")
    await db.delete(folder)
    await db.commit()


@router.get("/projects/{project_id}/topics/{topic_id}/workspace", response_model=WorkspaceResponse)
async def get_workspace(project_id: UUID, topic_id: UUID, db: Db, user: CurrentUser) -> WorkspaceResponse:
    folder = await require_topic(db, topic_id, project_id, user.id)
    return WorkspaceResponse(revision=folder.workspace_revision, state=folder.workspace_state)


@router.put("/projects/{project_id}/topics/{topic_id}/workspace", response_model=WorkspaceResponse)
async def save_workspace(project_id: UUID, topic_id: UUID, data: WorkspaceUpdate, db: Db, user: CurrentUser) -> WorkspaceResponse:
    folder = await db.scalar(select(TopicFolder).where(TopicFolder.id == topic_id, TopicFolder.project_id == project_id, TopicFolder.user_id == user.id).with_for_update())
    if folder is None:
        raise HTTPException(status_code=404, detail="Topic folder not found")
    if folder.workspace_revision != data.revision:
        raise HTTPException(status_code=409, detail="Workspace revision conflict")
    if not isinstance(data.state.get("documents"), list):
        raise HTTPException(status_code=422, detail="Workspace documents must be a list")
    if len(json.dumps(data.state, ensure_ascii=False).encode("utf-8")) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Workspace is too large")
    folder.workspace_state = data.state
    folder.workspace_revision += 1
    await db.commit()
    return WorkspaceResponse(revision=folder.workspace_revision, state=folder.workspace_state)
