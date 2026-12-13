"""Allow notes, flashcards and crossword artifacts and jobs.

Revision ID: 0003_more_artifact_types
Revises: 0002_projects
"""

from alembic import op

revision = "0003_more_artifact_types"
down_revision = "0002_projects"
branch_labels = None
depends_on = None

OLD_TYPES = "type IN ('quiz', 'presentation', 'infographic')"
NEW_TYPES = "type IN ('quiz', 'presentation', 'infographic', 'notes', 'flashcards', 'crossword')"


def upgrade() -> None:
    for table in ("artifacts", "generation_jobs"):
        op.drop_constraint(f"ck_{table}_type", table, type_="check")
        op.create_check_constraint(f"ck_{table}_type", table, NEW_TYPES)


def downgrade() -> None:
    for table in ("artifacts", "generation_jobs"):
        op.drop_constraint(f"ck_{table}_type", table, type_="check")
        op.create_check_constraint(f"ck_{table}_type", table, OLD_TYPES)
