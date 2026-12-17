"""Track every artifact created by one generation job."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_lesson_bundle"
down_revision = "0007_more_artifact_types"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("generation_jobs", sa.Column("result_artifact_ids", JSONB, nullable=False, server_default="[]"))
    op.execute("UPDATE generation_jobs SET result_artifact_ids = jsonb_build_array(artifact_id::text) WHERE artifact_id IS NOT NULL")


def downgrade() -> None:
    op.drop_column("generation_jobs", "result_artifact_ids")
