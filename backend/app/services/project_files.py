import asyncio
from contextlib import closing

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException

from app.core.config import settings
from app.models.source_material import SourceMaterial
from app.services.storage import SOURCE_BUCKET, storage


def _read(path: str, limit: int) -> bytes:
    obj = storage.client.get_object(Bucket=SOURCE_BUCKET, Key=path)
    with closing(obj["Body"]) as body:
        return body.read(limit + 1)


async def read_project_files(
    materials: list[SourceMaterial],
) -> list[tuple[str, bytes]]:
    limit = settings.max_upload_bytes
    if any(material.file_size > limit for material in materials):
        raise HTTPException(413, "Один из файлов превышает лимит размера.")

    files = []
    for material in materials:
        try:
            data = await asyncio.to_thread(_read, material.file_path, limit)
        except (BotoCoreError, ClientError, OSError):
            raise HTTPException(503, "Не удалось прочитать файл из проекта.") from None
        if len(data) > limit:
            raise HTTPException(413, "Один из файлов превышает лимит размера.")
        files.append((material.original_filename, data))
    return files
