import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.class_folder import ClassFolder
from app.models.project import Project
from app.models.topic_folder import TopicFolder
from app.models.source_material import SourceMaterial
from app.models.artifact import Artifact
from app.models.generation_job import GenerationJob
from app.models.user import User
from app.schemas.folders import ClassFolderList, ClassFolderResponse, FolderName, TopicFolderList, TopicFolderResponse, WorkspaceResponse, WorkspaceUpdate
from app.services.folders import require_class, require_topic
from app.services.projects import require_owned as require_project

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
async def delete_class(class_id: UUID, db: Db, user: CurrentUser) -> None:
    folder = await require_class(db, class_id, user.id)
    if folder.is_default or await db.scalar(select(func.count()).select_from(Project).where(Project.class_folder_id == class_id)):
        raise HTTPException(status_code=409, detail="Class folder is not empty or is the default")
    await db.delete(folder)
    await db.commit()


@router.get("/projects/{project_id}/topics", response_model=TopicFolderList)
async def list_topics(project_id: UUID, db: Db, user: CurrentUser) -> TopicFolderList:
    await require_project(db, project_id, user.id)
    items = list(await db.scalars(select(TopicFolder).where(TopicFolder.project_id == project_id).order_by(TopicFolder.is_default.desc(), TopicFolder.created_at, TopicFolder.id)))
    return TopicFolderList(items=items, total=len(items))


@router.post("/projects/{project_id}/topics", response_model=TopicFolderResponse, status_code=status.HTTP_201_CREATED)
async def create_topic(project_id: UUID, data: FolderName, db: Db, user: CurrentUser) -> TopicFolderResponse:
    await require_project(db, project_id, user.id)
    folder = TopicFolder(user_id=user.id, project_id=project_id, name=data.name)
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
async def delete_topic(project_id: UUID, topic_id: UUID, db: Db, user: CurrentUser) -> None:
    await require_project(db, project_id, user.id)
    folder = await require_topic(db, topic_id, project_id, user.id)
    if folder.is_default:
        raise HTTPException(status_code=409, detail="Default topic cannot be deleted")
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
