"""Store published student pages outside the browser."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0006_publications"
down_revision = "0005_topic_workspace_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", UUID(as_uuid=True), nullable=False),
        sa.Column("topic_folder_id", UUID(as_uuid=True), nullable=False),
        sa.Column("document_key", sa.String(100), nullable=False),
        sa.Column("token", UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["topic_folder_id", "project_id", "user_id"], ["topic_folders.id", "topic_folders.project_id", "topic_folders.user_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "topic_folder_id", "document_key"),
    )


def downgrade() -> None:
    op.drop_table("publications")
