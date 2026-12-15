"""Persist editable topic workspaces on the server."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_topic_workspace_state"
down_revision = "0004_learning_hierarchy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("topic_folders", sa.Column("workspace_state", JSONB(), nullable=True))
    op.add_column("topic_folders", sa.Column("workspace_revision", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("topic_folders", "workspace_revision")
    op.drop_column("topic_folders", "workspace_state")
