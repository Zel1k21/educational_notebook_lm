"""Class folders, subject workspaces, and topic folders.

Existing projects become subject workspaces in a default class. Their content
is assigned to a default topic, preserving every existing project and item ID.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_learning_hierarchy"
down_revision = "rokfor_file_deletions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "class_folders",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "user_id", name="uq_class_folders_id_user_id"),
    )
    op.create_index("ix_class_folders_user_id", "class_folders", ["user_id"])
    op.create_index("ix_class_folders_one_default_per_user", "class_folders", ["user_id"], unique=True, postgresql_where=sa.text("is_default"))
    op.add_column("projects", sa.Column("class_folder_id", sa.UUID(), nullable=True))
    op.execute(sa.text("INSERT INTO class_folders (id, user_id, name, is_default) SELECT gen_random_uuid(), id, 'Без класса', true FROM users"))
    op.execute(sa.text("UPDATE projects AS p SET class_folder_id = c.id FROM class_folders AS c WHERE p.user_id = c.user_id AND c.is_default"))
    op.alter_column("projects", "class_folder_id", nullable=False)
    op.create_index("ix_projects_class_folder_id", "projects", ["class_folder_id"])
    op.create_foreign_key("fk_projects_class_owner", "projects", "class_folders", ["class_folder_id", "user_id"], ["id", "user_id"], ondelete="RESTRICT")

    op.create_table(
        "topic_folders",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "project_id", "user_id", name="uq_topic_folders_id_project_owner"),
        sa.ForeignKeyConstraint(["project_id", "user_id"], ["projects.id", "projects.user_id"], name="fk_topic_folders_project_owner", ondelete="CASCADE"),
    )
    op.create_index("ix_topic_folders_project_id", "topic_folders", ["project_id"])
    op.create_index("ix_topic_folders_one_default_per_project", "topic_folders", ["project_id"], unique=True, postgresql_where=sa.text("is_default"))
    op.execute(sa.text("INSERT INTO topic_folders (id, user_id, project_id, name, is_default) SELECT gen_random_uuid(), user_id, id, 'Общие материалы', true FROM projects"))
    for table in ("source_materials", "artifacts", "generation_jobs"):
        op.add_column(table, sa.Column("topic_folder_id", sa.UUID(), nullable=True))
        op.execute(sa.text(f"UPDATE {table} AS item SET topic_folder_id = t.id FROM topic_folders AS t WHERE item.project_id = t.project_id AND t.is_default"))
        op.alter_column(table, "topic_folder_id", nullable=False)
        op.create_index(f"ix_{table}_topic_folder_id", table, ["topic_folder_id"])
        op.create_foreign_key(f"fk_{table}_topic_owner", table, "topic_folders", ["topic_folder_id", "project_id", "user_id"], ["id", "project_id", "user_id"], ondelete="RESTRICT")


def downgrade() -> None:
    for table in ("generation_jobs", "artifacts", "source_materials"):
        op.drop_constraint(f"fk_{table}_topic_owner", table, type_="foreignkey")
        op.drop_index(f"ix_{table}_topic_folder_id", table_name=table)
        op.drop_column(table, "topic_folder_id")
    op.drop_index("ix_topic_folders_one_default_per_project", table_name="topic_folders")
    op.drop_index("ix_topic_folders_project_id", table_name="topic_folders")
    op.drop_table("topic_folders")
    op.drop_constraint("fk_projects_class_owner", "projects", type_="foreignkey")
    op.drop_index("ix_projects_class_folder_id", table_name="projects")
    op.drop_column("projects", "class_folder_id")
    op.drop_index("ix_class_folders_one_default_per_user", table_name="class_folders")
    op.drop_index("ix_class_folders_user_id", table_name="class_folders")
    op.drop_table("class_folders")
