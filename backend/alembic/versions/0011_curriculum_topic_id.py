"""Store the selected federal curriculum topic on a lesson folder."""

from alembic import op
import sqlalchemy as sa


revision = "0011_curriculum_topic_id"
down_revision = "0010_solutions"


def upgrade():
    op.add_column("topic_folders", sa.Column("curriculum_topic_id", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("topic_folders", "curriculum_topic_id")
