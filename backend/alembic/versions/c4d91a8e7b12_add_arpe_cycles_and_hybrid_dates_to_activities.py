"""add_arpe_cycles_and_hybrid_dates_to_activities

Revision ID: c4d91a8e7b12
Revises: 3e38a20cf19c
Create Date: 2026-12-16 09:08:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "c4d91a8e7b12"
down_revision: Union[str, Sequence[str], None] = "3e38a20cf19c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("activities", sa.Column("arpe_entry_date_text", sa.Text(), nullable=True))
    op.add_column("activities", sa.Column("arpe_final_date_text", sa.Text(), nullable=True))
    op.add_column(
        "activities",
        sa.Column("arpe_ciclos", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("activities", "arpe_ciclos")
    op.drop_column("activities", "arpe_final_date_text")
    op.drop_column("activities", "arpe_entry_date_text")
