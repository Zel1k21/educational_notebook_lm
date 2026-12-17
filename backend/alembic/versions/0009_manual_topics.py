"""Stop creating an automatic topic while preserving existing content."""

from alembic import op

revision = "0009_manual_topics"
down_revision = "0008_lesson_bundle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DELETE FROM topic_folders AS t
        WHERE t.is_default AND t.workspace_state IS NULL
          AND NOT EXISTS (SELECT 1 FROM source_materials AS s WHERE s.topic_folder_id = t.id)
          AND NOT EXISTS (SELECT 1 FROM artifacts AS a WHERE a.topic_folder_id = t.id)
          AND NOT EXISTS (SELECT 1 FROM generation_jobs AS g WHERE g.topic_folder_id = t.id)
          AND NOT EXISTS (SELECT 1 FROM publications AS p WHERE p.topic_folder_id = t.id)
    """)
    op.execute("""
        UPDATE topic_folders SET name = 'Ранее созданные материалы', is_default = false
        WHERE is_default
    """)


def downgrade() -> None:
    pass
