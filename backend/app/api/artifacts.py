from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.repositories.artifacts import list_owned, list_versions
from app.schemas.artifacts import ArtifactCreate, ArtifactList, ArtifactResponse, ArtifactRestore, ArtifactUpdate, VersionList
from app.services.artifacts import create_artifact, delete_artifact, require_owned, restore_artifact, update_artifact
from app.services.projects import require_owned as require_project
from app.schemas.projects import MoveToProject
from app.schemas.folders import MoveToTopic
from app.services.folders import require_topic, resolve_topic_id

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.post("", response_model=ArtifactResponse, status_code=status.HTTP_201_CREATED)
async def create(data: ArtifactCreate, db: Db, user: CurrentUser) -> ArtifactResponse:
    return await create_artifact(db, user.id, data)


@router.get("", response_model=ArtifactList)
async def list_artifacts(db: Db, user: CurrentUser, limit: Limit = 20, offset: Offset = 0, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> ArtifactList:
    if project_id is not None:
        await require_project(db, project_id, user.id)
    if topic_folder_id is not None and project_id is None:
        raise HTTPException(status_code=422, detail="project_id is required with topic_folder_id")
    if topic_folder_id is not None:
        await require_topic(db, topic_folder_id, project_id, user.id)
    items, total = await list_owned(db, user.id, limit, offset, project_id, topic_folder_id)
    return ArtifactList(items=items, total=total, limit=limit, offset=offset)


@router.patch("/{artifact_id}/project", response_model=ArtifactResponse)
async def move_artifact(artifact_id: UUID, data: MoveToProject, db: Db, user: CurrentUser) -> ArtifactResponse:
    artifact = await require_owned(db, artifact_id, user.id, lock=True)
    await require_project(db, data.project_id, user.id)
    topic_folder_id = await resolve_topic_id(db, user.id, data.project_id, None)
    artifact.project_id = data.project_id
    artifact.topic_folder_id = topic_folder_id
    await db.commit()
    await db.refresh(artifact)
    return artifact


@router.patch("/{artifact_id}/topic", response_model=ArtifactResponse)
async def move_artifact_topic(artifact_id: UUID, data: MoveToTopic, db: Db, user: CurrentUser) -> ArtifactResponse:
    artifact = await require_owned(db, artifact_id, user.id, lock=True)
    artifact.topic_folder_id = (await require_topic(db, data.topic_folder_id, artifact.project_id, user.id)).id
    await db.commit()
    await db.refresh(artifact)
    return artifact


@router.get("/{artifact_id}", response_model=ArtifactResponse)
async def get_artifact(artifact_id: UUID, db: Db, user: CurrentUser) -> ArtifactResponse:
    return await require_owned(db, artifact_id, user.id)


@router.put("/{artifact_id}", response_model=ArtifactResponse)
async def update(artifact_id: UUID, data: ArtifactUpdate, db: Db, user: CurrentUser) -> ArtifactResponse:
    return await update_artifact(db, artifact_id, user.id, data)


@router.delete("/{artifact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(artifact_id: UUID, db: Db, user: CurrentUser) -> None:
    await delete_artifact(db, artifact_id, user.id)


@router.get("/{artifact_id}/versions", response_model=VersionList)
async def versions(artifact_id: UUID, db: Db, user: CurrentUser, limit: Limit = 20, offset: Offset = 0) -> VersionList:
    await require_owned(db, artifact_id, user.id)
    items, total = await list_versions(db, artifact_id, limit, offset)
    return VersionList(items=items, total=total, limit=limit, offset=offset)


@router.post("/{artifact_id}/restore", response_model=ArtifactResponse)
async def restore(artifact_id: UUID, data: ArtifactRestore, db: Db, user: CurrentUser) -> ArtifactResponse:
    return await restore_artifact(db, artifact_id, user.id, data)
