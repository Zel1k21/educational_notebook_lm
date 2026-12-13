from pathlib import PurePath
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.source_material import SourceMaterial
from app.models.generation_job import GenerationJobSource
from app.repositories.materials import get_owned
from app.services.storage import storage
from app.services.projects import resolve_project_id

ALLOWED_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
}


async def require_owned(db: AsyncSession, material_id: UUID, user_id: UUID) -> SourceMaterial:
    material = await get_owned(db, material_id, user_id)
    if material is None:
        raise HTTPException(status_code=404, detail="Material not found")
    return material


async def create_material(db: AsyncSession, user_id: UUID, title: str, file: UploadFile, project_id: UUID | None = None) -> SourceMaterial:
    selected_project_id = await resolve_project_id(db, user_id, project_id)
    content_type = file.content_type or ""
    file_type = ALLOWED_TYPES.get(content_type)
    if file_type is None:
        raise HTTPException(status_code=400, detail="Unsupported file type")
    filename = PurePath((file.filename or "").replace("\\", "/")).name
    if not filename or len(filename) > 255 or not filename.lower().endswith(f".{file_type}"):
        raise HTTPException(status_code=400, detail="Filename does not match file type")
    data = await file.read(settings.max_upload_bytes + 1)
    if not data or len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=400, detail="File is empty or too large")
    if file_type == "pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid PDF file")
    if file_type in {"docx", "pptx"} and not data.startswith(b"PK\x03\x04"):
        raise HTTPException(status_code=400, detail="Invalid Office file")
    if file_type == "txt":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="Text file must be UTF-8") from None
    key = f"{user_id}/{uuid4()}.{file_type}"
    try:
        await storage.upload(key, data, content_type)
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(status_code=503, detail="File storage unavailable") from None
    material = SourceMaterial(
        user_id=user_id, project_id=selected_project_id, title=title, original_filename=filename, file_path=key,
        file_type=file_type, file_size=len(data), processing_status="pending",
    )
    db.add(material)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await storage.delete(key)
        raise
    await db.refresh(material)
    return material


async def delete_material(db: AsyncSession, material_id: UUID, user_id: UUID) -> None:
    material = await db.scalar(select(SourceMaterial).where(SourceMaterial.id == material_id, SourceMaterial.user_id == user_id).with_for_update())
    if material is None:
        raise HTTPException(status_code=404, detail="Material not found")
    referenced = await db.scalar(select(GenerationJobSource.job_id).where(GenerationJobSource.source_material_id == material.id).limit(1))
    if referenced is not None:
        raise HTTPException(status_code=409, detail="Material is used by a generation job")
    try:
        await storage.delete(material.file_path)
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(status_code=503, detail="File storage unavailable") from None
    await db.delete(material)
    await db.commit()
