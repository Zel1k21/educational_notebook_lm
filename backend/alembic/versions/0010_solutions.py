from alembic import op

revision = "0010_solutions"
down_revision = "0009_manual_topics"


def upgrade():
    op.execute("""
        CREATE TABLE solutions (
            id uuid PRIMARY KEY,
            publication_id uuid NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
            student varchar(161) NOT NULL, grade varchar(20) NOT NULL,
            title varchar(255) NOT NULL, answers varchar NOT NULL,
            score integer NOT NULL, total integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.create_index("ix_solutions_publication_id", "solutions", ["publication_id"])


def downgrade():
    op.drop_table("solutions")
