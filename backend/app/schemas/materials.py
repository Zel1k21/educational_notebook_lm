from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MaterialResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    topic_folder_id: UUID
    title: str
    original_filename: str
    file_type: str
    file_size: int
    processing_status: str
    created_at: datetime


class MaterialList(BaseModel):
    items: list[MaterialResponse]
    total: int
    limit: int
    offset: int


class DownloadResponse(BaseModel):
    url: str
    expires_in: int
