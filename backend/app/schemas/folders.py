from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FolderName(BaseModel):
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Folder name cannot be blank")
        return value


class TopicFolderCreate(FolderName):
    curriculum_topic_id: str | None = Field(default=None, max_length=100)


class ClassFolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    is_default: bool
    created_at: datetime
    updated_at: datetime


class TopicFolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    name: str
    curriculum_topic_id: str | None
    is_default: bool
    created_at: datetime
    updated_at: datetime


class ClassFolderList(BaseModel):
    items: list[ClassFolderResponse]
    total: int


class TopicFolderList(BaseModel):
    items: list[TopicFolderResponse]
    total: int


class MoveToTopic(BaseModel):
    topic_folder_id: UUID


class WorkspaceResponse(BaseModel):
    revision: int
    state: dict | None


class WorkspaceUpdate(BaseModel):
    revision: int = Field(ge=1)
    state: dict
