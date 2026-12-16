from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ArtifactType = Literal["quiz", "presentation", "infographic", "notes", "flashcards", "crossword", "lesson_plan", "fill_in_the_blank"]


class ArtifactCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    type: ArtifactType
    content: dict
    template_id: UUID | None = None
    project_id: UUID | None = None
    topic_folder_id: UUID | None = None


class ArtifactUpdate(BaseModel):
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    content: dict


class ArtifactRestore(BaseModel):
    revision: int = Field(ge=1)
    version_number: int = Field(ge=1)


class ArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    project_id: UUID
    topic_folder_id: UUID
    title: str
    type: ArtifactType
    content: dict
    schema_version: int
    revision: int
    is_edited: bool
    template_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ArtifactVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    artifact_id: UUID
    version_number: int
    content: dict
    created_at: datetime


class ArtifactList(BaseModel):
    items: list[ArtifactResponse]
    total: int
    limit: int
    offset: int


class VersionList(BaseModel):
    items: list[ArtifactVersionResponse]
    total: int
    limit: int
    offset: int
