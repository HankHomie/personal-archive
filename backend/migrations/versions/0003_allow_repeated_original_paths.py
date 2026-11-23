"""Allow the same relative original path in different item directories.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "uq": "uq_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    with op.batch_alter_table(
        "archive_items",
        naming_convention=NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint(
            "uq_archive_items_original_path",
            type_="unique",
        )


def downgrade() -> None:
    with op.batch_alter_table(
        "archive_items",
        naming_convention=NAMING_CONVENTION,
    ) as batch_op:
        batch_op.create_unique_constraint(
            "uq_archive_items_original_path",
            ["original_path"],
        )
