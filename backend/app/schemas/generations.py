from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.artifacts import ArtifactType


class GenerationCreate(BaseModel):
    type: ArtifactType
    project_id: UUID | None = None
    topic_folder_id: UUID | None = None
    source_material_ids: list[UUID] = Field(min_length=1, max_length=4)
    parameters: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_sources(self) -> "GenerationCreate":
        if len(set(self.source_material_ids)) != len(self.source_material_ids):
            raise ValueError("Duplicate source material IDs")
        return self


class GenerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    project_id: UUID
    topic_folder_id: UUID
    artifact_id: UUID | None
    result_artifact_ids: list[UUID] = Field(default_factory=list)
    type: ArtifactType
    source_material_ids: list[UUID]
    parameters: dict
    status: str
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class GenerationList(BaseModel):
    items: list[GenerationResponse]
    total: int
    limit: int
    offset: int
