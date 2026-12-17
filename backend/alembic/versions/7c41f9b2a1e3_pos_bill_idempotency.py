"""pos_bill_idempotency

Revision ID: 7c41f9b2a1e3
Revises: 0585c629a921
Create Date: 2026-12-09 18:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7c41f9b2a1e3'
down_revision: Union[str, Sequence[str], None] = '0585c629a921'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('pos_bills', sa.Column('business_id', sa.Integer(), nullable=True))
    op.add_column('pos_bills', sa.Column('idempotency_key', sa.String(length=128), nullable=True))
    op.add_column('pos_bills', sa.Column('request_hash', sa.String(length=64), nullable=True))

    op.create_index(op.f('ix_pos_bills_business_id'), 'pos_bills', ['business_id'], unique=False)
    op.create_foreign_key(
        'fk_pos_bills_business_id',
        'pos_bills',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='RESTRICT',
    )

    # Backfill business_id for all existing genuine POS bills without altering billing figures
    op.execute(
        """
        UPDATE pos_bills pb
        SET business_id = br.business_id
        FROM branches br
        WHERE pb.branch_id = br.id
          AND pb.business_id IS NULL
        """
    )

    op.create_index(
        'uq_pos_bills_business_idempotency_key',
        'pos_bills',
        ['business_id', 'idempotency_key'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL AND idempotency_key IS NOT NULL'),
    )


def downgrade() -> None:
    op.drop_index('uq_pos_bills_business_idempotency_key', table_name='pos_bills')
    op.drop_constraint('fk_pos_bills_business_id', 'pos_bills', type_='foreignkey')
    op.drop_index(op.f('ix_pos_bills_business_id'), table_name='pos_bills')
    op.drop_column('pos_bills', 'request_hash')
    op.drop_column('pos_bills', 'idempotency_key')
    op.drop_column('pos_bills', 'business_id')
