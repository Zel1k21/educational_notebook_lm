from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.project import Project
from app.models.user import User
from app.repositories.projects import list_owned
from app.schemas.projects import ProjectCreate, ProjectList, ProjectResponse, ProjectUpdate
from app.services.projects import delete_project, require_owned
from app.services.folders import resolve_class_id
from app.models.topic_folder import TopicFolder

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create(data: ProjectCreate, db: Db, user: CurrentUser) -> ProjectResponse:
    class_folder_id = await resolve_class_id(db, user.id, data.class_folder_id)
    project = Project(user_id=user.id, class_folder_id=class_folder_id, name=data.name.strip())
    db.add(project)
    await db.flush()
    db.add(TopicFolder(user_id=user.id, project_id=project.id, name="Общие материалы", is_default=True))
    await db.commit()
    await db.refresh(project)
    return project


@router.get("", response_model=ProjectList)
async def list_projects(db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0) -> ProjectList:
    items, total = await list_owned(db, user.id, limit, offset)
    return ProjectList(items=items, total=total, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: UUID, db: Db, user: CurrentUser) -> ProjectResponse:
    return await require_owned(db, project_id, user.id)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def rename(project_id: UUID, data: ProjectUpdate, db: Db, user: CurrentUser) -> ProjectResponse:
    project = await require_owned(db, project_id, user.id, lock=True)
    project.name = data.name.strip()
    if data.class_folder_id is not None:
        project.class_folder_id = await resolve_class_id(db, user.id, data.class_folder_id)
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(project_id: UUID, db: Db, user: CurrentUser, with_contents: bool = False) -> None:
    await delete_project(db, project_id, user.id, with_contents=with_contents)
