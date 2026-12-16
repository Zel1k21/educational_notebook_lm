import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint("type IN ('quiz', 'presentation', 'infographic', 'notes', 'flashcards', 'crossword', 'lesson_plan', 'fill_in_the_blank')", name="ck_artifacts_type"),
        CheckConstraint("revision >= 1", name="ck_artifacts_revision"),
        CheckConstraint("schema_version >= 1", name="ck_artifacts_schema_version"),
        ForeignKeyConstraint(["project_id", "user_id"], ["projects.id", "projects.user_id"], name="fk_artifacts_project_owner", ondelete="RESTRICT"),
        ForeignKeyConstraint(["topic_folder_id", "project_id", "user_id"], ["topic_folders.id", "topic_folders.project_id", "topic_folders.user_id"], name="fk_artifacts_topic_owner", ondelete="RESTRICT"),
        Index("ix_artifacts_user_created", "user_id", "created_at"),
        Index("ix_artifacts_project_created", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    topic_folder_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    is_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    template_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
