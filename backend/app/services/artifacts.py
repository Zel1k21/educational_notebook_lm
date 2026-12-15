from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.artifact_version import ArtifactVersion
from app.models.template import Template
from app.repositories.artifacts import get_owned
from app.schemas.artifacts import ArtifactCreate, ArtifactRestore, ArtifactUpdate
from app.services.artifact_validation import validate_content
from app.services.projects import resolve_project_id
from app.services.folders import resolve_topic_id


async def create_artifact(db: AsyncSession, user_id: UUID, data: ArtifactCreate) -> Artifact:
    validate_content(data.type, data.content)
    project_id = await resolve_project_id(db, user_id, data.project_id)
    topic_folder_id = await resolve_topic_id(db, user_id, project_id, data.topic_folder_id)
    if data.template_id is not None:
        template = await db.get(Template, data.template_id)
        if template is None:
            raise HTTPException(status_code=404, detail="Template not found")
        if template.type != data.type:
            raise HTTPException(status_code=422, detail="Template type does not match artifact type")
    artifact = Artifact(user_id=user_id, project_id=project_id, topic_folder_id=topic_folder_id, title=data.title, type=data.type, content=data.content, template_id=data.template_id)
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)
    return artifact


async def require_owned(db: AsyncSession, artifact_id: UUID, user_id: UUID, *, lock: bool = False) -> Artifact:
    artifact = await get_owned(db, artifact_id, user_id, lock=lock)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return artifact


async def update_artifact(db: AsyncSession, artifact_id: UUID, user_id: UUID, data: ArtifactUpdate) -> Artifact:
    artifact = await require_owned(db, artifact_id, user_id, lock=True)
    if artifact.revision != data.revision:
        raise HTTPException(status_code=409, detail="Artifact revision conflict")
    validate_content(artifact.type, data.content)
    db.add(ArtifactVersion(artifact_id=artifact.id, version_number=artifact.revision, content=artifact.content))
    artifact.title = data.title
    artifact.content = data.content
    artifact.revision += 1
    artifact.is_edited = True
    await db.commit()
    await db.refresh(artifact)
    return artifact


async def restore_artifact(db: AsyncSession, artifact_id: UUID, user_id: UUID, data: ArtifactRestore) -> Artifact:
    artifact = await require_owned(db, artifact_id, user_id, lock=True)
    if artifact.revision != data.revision:
        raise HTTPException(status_code=409, detail="Artifact revision conflict")
    version = await db.scalar(select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact.id, ArtifactVersion.version_number == data.version_number))
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found")
    validate_content(artifact.type, version.content)
    db.add(ArtifactVersion(artifact_id=artifact.id, version_number=artifact.revision, content=artifact.content))
    artifact.content = version.content
    artifact.revision += 1
    artifact.is_edited = True
    await db.commit()
    await db.refresh(artifact)
    return artifact


async def delete_artifact(db: AsyncSession, artifact_id: UUID, user_id: UUID) -> None:
    artifact = await require_owned(db, artifact_id, user_id)
    await db.delete(artifact)
    await db.commit()
