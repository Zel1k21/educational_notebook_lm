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

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
async def upload(db: Db, user: CurrentUser, title: Annotated[str, Form(min_length=1, max_length=255)], file: Annotated[UploadFile, File()]) -> MaterialResponse:
    try:
        return await create_material(db, user.id, title, file)
    finally:
        await file.close()


@router.get("", response_model=MaterialList)
async def list_materials(db: Db, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0) -> MaterialList:
    items, total = await list_owned(db, user.id, limit, offset)
    return MaterialList(items=items, total=total, limit=limit, offset=offset)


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
