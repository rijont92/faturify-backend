"""Add live DB connection fields (port, last test).

Revision ID: 002_db_connection_live
Revises: 001_initial
Create Date: 2026-07-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "002_db_connection_live"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "database_connections",
        sa.Column("port", sa.Integer(), nullable=False, server_default="5432"),
    )
    op.add_column(
        "database_connections",
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "database_connections",
        sa.Column("last_message", sa.Text(), nullable=True),
    )
    op.alter_column("database_connections", "port", server_default=None)


def downgrade() -> None:
    op.drop_column("database_connections", "last_message")
    op.drop_column("database_connections", "last_tested_at")
    op.drop_column("database_connections", "port")
