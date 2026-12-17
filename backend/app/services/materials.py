from pathlib import PurePath
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.source_material import SourceMaterial
from app.services.file_deletion import detach_deletion_sources, queue_file_deletion
from app.repositories.materials import get_owned
from app.services.storage import storage
from app.services.projects import resolve_project_id
from app.services.folders import resolve_topic_id

ALLOWED_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


async def require_owned(db: AsyncSession, material_id: UUID, user_id: UUID) -> SourceMaterial:
    material = await get_owned(db, material_id, user_id)
    if material is None:
        raise HTTPException(status_code=404, detail="Material not found")
    return material


async def create_material(db: AsyncSession, user_id: UUID, title: str, file: UploadFile, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> SourceMaterial:
    selected_project_id = await resolve_project_id(db, user_id, project_id)
    selected_topic_id = await resolve_topic_id(db, user_id, selected_project_id, topic_folder_id)
    content_type = file.content_type or ""
    file_type = ALLOWED_TYPES.get(content_type)
    if file_type is None:
        raise HTTPException(status_code=400, detail="Unsupported file type")
    filename = PurePath((file.filename or "").replace("\\", "/")).name
    suffixes = (".jpg", ".jpeg") if file_type == "jpg" else (f".{file_type}",)
    if not filename or len(filename) > 255 or not filename.lower().endswith(suffixes):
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
    if file_type == "png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=400, detail="Invalid PNG file")
    if file_type == "jpg" and not (data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")):
        raise HTTPException(status_code=400, detail="Invalid JPEG file")
    if file_type == "webp" and not (data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
        raise HTTPException(status_code=400, detail="Invalid WebP file")
    key = f"{user_id}/{uuid4()}.{file_type}"
    try:
        await storage.upload(key, data, content_type)
    except (BotoCoreError, ClientError, OSError):
        raise HTTPException(status_code=503, detail="File storage unavailable") from None
    material = SourceMaterial(
        user_id=user_id, project_id=selected_project_id, topic_folder_id=selected_topic_id, title=title, original_filename=filename, file_path=key,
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
    await detach_deletion_sources(db, [material.id])
    queue_file_deletion(db, material.file_path)
    await db.delete(material)
    await db.commit()
