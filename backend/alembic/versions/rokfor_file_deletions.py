"""Track MinIO files awaiting cleanup."""
from alembic import op
import sqlalchemy as sa

revision = "rokfor_file_deletions"
down_revision = "0003_more_artifact_types"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pending_file_deletions",
        sa.Column("file_path", sa.Text(), primary_key=True),
        sa.Column("retry_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pending_file_deletions_retry_at", "pending_file_deletions", ["retry_at"])


def downgrade() -> None:
    op.drop_index("ix_pending_file_deletions_retry_at", table_name="pending_file_deletions")
    op.drop_table("pending_file_deletions")
