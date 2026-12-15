from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.artifact_version import ArtifactVersion


async def get_owned(db: AsyncSession, artifact_id: UUID, user_id: UUID, *, lock: bool = False) -> Artifact | None:
    statement = select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    return await db.scalar(statement)


async def list_owned(db: AsyncSession, user_id: UUID, limit: int, offset: int, project_id: UUID | None = None, topic_folder_id: UUID | None = None) -> tuple[list[Artifact], int]:
    condition = [Artifact.user_id == user_id]
    if project_id is not None:
        condition.append(Artifact.project_id == project_id)
    if topic_folder_id is not None:
        condition.append(Artifact.topic_folder_id == topic_folder_id)
    total = await db.scalar(select(func.count()).select_from(Artifact).where(*condition))
    result = await db.scalars(select(Artifact).where(*condition).order_by(Artifact.created_at.desc(), Artifact.id.desc()).limit(limit).offset(offset))
    return list(result), total or 0


async def list_versions(db: AsyncSession, artifact_id: UUID, limit: int, offset: int) -> tuple[list[ArtifactVersion], int]:
    total = await db.scalar(select(func.count()).select_from(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact_id))
    result = await db.scalars(select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact_id).order_by(ArtifactVersion.version_number.desc()).limit(limit).offset(offset))
    return list(result), total or 0
