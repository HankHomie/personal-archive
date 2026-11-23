"""Add MVP archive item integrity and directory fields.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("archive_items") as batch_op:
        batch_op.add_column(sa.Column("item_key", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("item_path", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("original_filename", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("media_type", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("size_bytes", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("sha256", sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint("uq_archive_items_item_key", ["item_key"])
        batch_op.create_unique_constraint("uq_archive_items_item_path", ["item_path"])

    # 0001 was only a skeleton and had no item creation API. These values make
    # an accidental pre-MVP row explicit while allowing the columns to become required.
    op.execute(
        """
        UPDATE archive_items
        SET item_key = printf('legacy-%d', id),
            item_path = printf('legacy-%d', id),
            original_filename = original_path,
            size_bytes = 0,
            sha256 = printf('%064d', 0)
        WHERE item_key IS NULL
        """
    )
    with op.batch_alter_table("archive_items") as batch_op:
        batch_op.alter_column("item_key", nullable=False)
        batch_op.alter_column("item_path", nullable=False)
        batch_op.alter_column("original_filename", nullable=False)
        batch_op.alter_column("size_bytes", nullable=False)
        batch_op.alter_column("sha256", nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("archive_items") as batch_op:
        batch_op.drop_constraint("uq_archive_items_item_path", type_="unique")
        batch_op.drop_constraint("uq_archive_items_item_key", type_="unique")
        batch_op.drop_column("sha256")
        batch_op.drop_column("size_bytes")
        batch_op.drop_column("media_type")
        batch_op.drop_column("original_filename")
        batch_op.drop_column("item_path")
        batch_op.drop_column("item_key")
