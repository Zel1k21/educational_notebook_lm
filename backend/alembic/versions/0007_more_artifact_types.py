"""Allow lesson plans and fill-in-the-blank tasks."""

from alembic import op

revision = "0007_more_artifact_types"
down_revision = "0006_publications"
branch_labels = None
depends_on = None

OLD = "'quiz', 'presentation', 'infographic', 'notes', 'flashcards', 'crossword'"
NEW = OLD + ", 'lesson_plan', 'fill_in_the_blank'"


def upgrade() -> None:
    op.drop_constraint("ck_artifacts_type", "artifacts", type_="check")
    op.create_check_constraint("ck_artifacts_type", "artifacts", f"type IN ({NEW})")
    op.drop_constraint("ck_generation_jobs_type", "generation_jobs", type_="check")
    op.create_check_constraint("ck_generation_jobs_type", "generation_jobs", f"type IN ({NEW})")


def downgrade() -> None:
    op.drop_constraint("ck_artifacts_type", "artifacts", type_="check")
    op.create_check_constraint("ck_artifacts_type", "artifacts", f"type IN ({OLD})")
    op.drop_constraint("ck_generation_jobs_type", "generation_jobs", type_="check")
    op.create_check_constraint("ck_generation_jobs_type", "generation_jobs", f"type IN ({OLD})")
