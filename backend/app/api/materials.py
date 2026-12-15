import asyncio
from contextlib import closing
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.repositories.materials import list_owned
from app.schemas.materials import DownloadResponse, MaterialList, MaterialResponse
from app.services.materials import ALLOWED_TYPES, create_material, delete_material, require_owned
from app.services.storage import SOURCE_BUCKET, storage
from app.services.projects import require_owned as require_project
from app.schemas.projects import MoveToProject
from app.schemas.folders import MoveToTopic
from app.services.folders import require_topic, resolve_topic_id

router = APIRouter()
MIME_BY_TYPE = {kind: mime for mime, kind in ALLOWED_TYPES.items()}
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
async def upload(db: Db, user: CurrentUser, title: Annotated[str, Form(min_length=1, max_length=255)], file: Annotated[UploadFile, File()], project_id: Annotated[UUID | None, Form()] = None, topic_folder_id: Annotated[UUID | None, Form()] = None) -> MaterialResponse:
    try:
        return await create_material(db, user.id, title, file, project_id, topic_folder_id)
    finally:
        await file.close()


@router.get("", response_model=MaterialList)
async def list_materials(db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> MaterialList:
    if project_id is not None:
        await require_project(db, project_id, user.id)
    if topic_folder_id is not None and project_id is None:
        raise HTTPException(status_code=422, detail="project_id is required with topic_folder_id")
    if topic_folder_id is not None:
        await require_topic(db, topic_folder_id, project_id, user.id)
    items, total = await list_owned(db, user.id, limit, offset, project_id, topic_folder_id)
    return MaterialList(items=items, total=total, limit=limit, offset=offset)


@router.patch("/{material_id}/project", response_model=MaterialResponse)
async def move_material(material_id: UUID, data: MoveToProject, db: Db, user: CurrentUser) -> MaterialResponse:
    material = await require_owned(db, material_id, user.id)
    await require_project(db, data.project_id, user.id)
    topic_folder_id = await resolve_topic_id(db, user.id, data.project_id, None)
    material.project_id = data.project_id
    material.topic_folder_id = topic_folder_id
    await db.commit()
    await db.refresh(material)
    return material


@router.patch("/{material_id}/topic", response_model=MaterialResponse)
async def move_material_topic(material_id: UUID, data: MoveToTopic, db: Db, user: CurrentUser) -> MaterialResponse:
    material = await require_owned(db, material_id, user.id)
    material.topic_folder_id = (await require_topic(db, data.topic_folder_id, material.project_id, user.id)).id
    await db.commit()
    await db.refresh(material)
    return material


@router.get("/{material_id}", response_model=MaterialResponse)
async def get_material(material_id: UUID, db: Db, user: CurrentUser) -> MaterialResponse:
    return await require_owned(db, material_id, user.id)


@router.get("/{material_id}/download", response_model=DownloadResponse)
async def download(material_id: UUID, db: Db, user: CurrentUser) -> DownloadResponse:
    material = await require_owned(db, material_id, user.id)
    return DownloadResponse(url=storage.download_url(material.file_path), expires_in=900)


@router.get("/{material_id}/file")
async def read_file(material_id: UUID, db: Db, user: CurrentUser) -> Response:
    material = await require_owned(db, material_id, user.id)

    def fetch_bytes() -> bytes:
        response = storage.client.get_object(Bucket=SOURCE_BUCKET, Key=material.file_path)
        with closing(response["Body"]) as body:
            return body.read()

    try:
        content = await asyncio.to_thread(fetch_bytes)
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(status_code=503, detail="File storage unavailable") from None
    return Response(content, media_type=MIME_BY_TYPE[material.file_type], headers={"Cache-Control": "private, no-store"})


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(material_id: UUID, db: Db, user: CurrentUser) -> None:
    await delete_material(db, material_id, user.id)
