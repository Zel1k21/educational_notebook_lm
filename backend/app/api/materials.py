from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.repositories.materials import list_owned
from app.schemas.materials import DownloadResponse, MaterialList, MaterialResponse
from app.services.materials import create_material, delete_material, require_owned
from app.services.storage import storage
from app.services.projects import require_owned as require_project
from app.schemas.projects import MoveToProject

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
async def upload(db: Db, user: CurrentUser, title: Annotated[str, Form(min_length=1, max_length=255)], file: Annotated[UploadFile, File()], project_id: Annotated[UUID | None, Form()] = None) -> MaterialResponse:
    try:
        return await create_material(db, user.id, title, file, project_id)
    finally:
        await file.close()


@router.get("", response_model=MaterialList)
async def list_materials(db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0, project_id: UUID | None = None) -> MaterialList:
    if project_id is not None:
        await require_project(db, project_id, user.id)
    items, total = await list_owned(db, user.id, limit, offset, project_id)
    return MaterialList(items=items, total=total, limit=limit, offset=offset)


@router.patch("/{material_id}/project", response_model=MaterialResponse)
async def move_material(material_id: UUID, data: MoveToProject, db: Db, user: CurrentUser) -> MaterialResponse:
    material = await require_owned(db, material_id, user.id)
    await require_project(db, data.project_id, user.id)
    material.project_id = data.project_id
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


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(material_id: UUID, db: Db, user: CurrentUser) -> None:
    await delete_material(db, material_id, user.id)
