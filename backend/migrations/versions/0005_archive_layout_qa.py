"""Add archive QA state for the 0.3.2 layout.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("archive_items", sa.Column("qa_status", sa.String(length=32)))
    op.add_column("archive_items", sa.Column("qa_report_path", sa.Text()))


def downgrade() -> None:
    op.drop_column("archive_items", "qa_report_path")
    op.drop_column("archive_items", "qa_status")
