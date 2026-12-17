"""consolidate_three_roles

Revision ID: d3f8a1c20e41
Revises: c2a7e4f19b30
Create Date: 2026-12-17 08:40:00.000000

Safely migrate legacy 'inventory_manager' and 'reviewer' users into the
consolidated 3-role architecture (owner_admin, branch_manager, cashier).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3f8a1c20e41"
down_revision: Union[str, Sequence[str], None] = "c2a7e4f19b30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE users SET role = 'branch_manager' "
            "WHERE role = 'inventory_manager' AND branch_id IS NOT NULL"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE users SET role = 'owner_admin' "
            "WHERE role = 'inventory_manager' AND branch_id IS NULL"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE users SET role = 'owner_admin' "
            "WHERE role = 'reviewer' AND business_id IS NOT NULL"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE users SET role = 'owner_admin', is_active = false "
            "WHERE role = 'reviewer' AND business_id IS NULL"
        )
    )


def downgrade() -> None:
    pass
