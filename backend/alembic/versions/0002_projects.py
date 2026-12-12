"""Add project folders and move existing records into default projects.

Revision ID: 0002_projects
Revises: 0001_initial
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_projects"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "user_id", name="uq_projects_id_user_id"),
    )
    op.create_index("ix_projects_user_id", "projects", ["user_id"])
    op.create_index("ix_projects_one_default_per_user", "projects", ["user_id"], unique=True, postgresql_where=sa.text("is_default"))

    for table in ("source_materials", "artifacts", "generation_jobs"):
        op.add_column(table, sa.Column("project_id", sa.UUID(), nullable=True))

    op.execute(sa.text("INSERT INTO projects (id, user_id, name, is_default) SELECT gen_random_uuid(), id, 'Без названия', true FROM users"))
    for table in ("source_materials", "artifacts", "generation_jobs"):
        op.execute(sa.text(f"UPDATE {table} AS item SET project_id = project.id FROM projects AS project WHERE item.user_id = project.user_id AND project.is_default"))
        op.alter_column(table, "project_id", nullable=False)
        op.create_foreign_key(f"fk_{table}_project_owner", table, "projects", ["project_id", "user_id"], ["id", "user_id"], ondelete="RESTRICT")
        op.create_index(f"ix_{table}_project_created", table, ["project_id", "created_at"])


def downgrade() -> None:
    for table in ("generation_jobs", "artifacts", "source_materials"):
        op.drop_index(f"ix_{table}_project_created", table_name=table)
        op.drop_constraint(f"fk_{table}_project_owner", table, type_="foreignkey")
        op.drop_column(table, "project_id")
    op.drop_index("ix_projects_one_default_per_user", table_name="projects")
    op.drop_index("ix_projects_user_id", table_name="projects")
    op.drop_table("projects")
