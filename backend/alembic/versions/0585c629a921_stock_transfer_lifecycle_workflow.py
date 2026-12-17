"""stock_transfer_lifecycle_workflow

Revision ID: 0585c629a921
Revises: b6e80dd71ad3
Create Date: 2026-12-02 21:34:02.540703

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0585c629a921'
down_revision: Union[str, Sequence[str], None] = 'b6e80dd71ad3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'stock_transfer_items',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('transfer_id', sa.String(length=64), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=True),
        sa.Column('sku', sa.String(length=64), nullable=False),
        sa.Column('product_name', sa.String(length=180), nullable=False),
        sa.Column('unit_of_measurement', sa.String(length=32), server_default='pcs', nullable=False),
        sa.Column('requested_qty', sa.Integer(), nullable=False),
        sa.Column('dispatched_qty', sa.Integer(), server_default='0', nullable=False),
        sa.Column('received_qty', sa.Integer(), server_default='0', nullable=False),
        sa.CheckConstraint('dispatched_qty >= 0', name='ck_transfer_item_dispatched_non_negative'),
        sa.CheckConstraint('received_qty >= 0', name='ck_transfer_item_received_non_negative'),
        sa.CheckConstraint('requested_qty > 0', name='ck_transfer_item_requested_positive'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], name='fk_transfer_items_product_id', ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['transfer_id'], ['stock_transfers.id'], name='fk_transfer_items_transfer_id', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_stock_transfer_items_product_id'), 'stock_transfer_items', ['product_id'], unique=False)
    op.create_index(op.f('ix_stock_transfer_items_sku'), 'stock_transfer_items', ['sku'], unique=False)
    op.create_index(op.f('ix_stock_transfer_items_transfer_id'), 'stock_transfer_items', ['transfer_id'], unique=False)

    op.add_column('stock_transfers', sa.Column('transfer_number', sa.String(length=32), nullable=True))
    op.add_column('stock_transfers', sa.Column('business_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('product_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('dispatched_qty', sa.Integer(), server_default='0', nullable=False))
    op.add_column('stock_transfers', sa.Column('received_qty', sa.Integer(), server_default='0', nullable=False))
    op.add_column('stock_transfers', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('stock_transfers', sa.Column('is_invalid', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('stock_transfers', sa.Column('validation_error', sa.Text(), nullable=True))
    op.add_column('stock_transfers', sa.Column('created_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('submitted_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('rejected_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('dispatched_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('received_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('cancelled_by_user_id', sa.Integer(), nullable=True))
    op.add_column('stock_transfers', sa.Column('rejection_reason', sa.Text(), nullable=True))
    op.add_column('stock_transfers', sa.Column('cancellation_reason', sa.Text(), nullable=True))
    op.add_column('stock_transfers', sa.Column('receipt_notes', sa.Text(), nullable=True))
    op.add_column('stock_transfers', sa.Column('created_at', sa.DateTime(timezone=True), server_default='now()', nullable=False))
    op.add_column('stock_transfers', sa.Column('updated_at', sa.DateTime(timezone=True), server_default='now()', nullable=False))
    op.add_column('stock_transfers', sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('stock_transfers', sa.Column('rejected_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('stock_transfers', sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('stock_transfers', sa.Column('received_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('stock_transfers', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))

    # Backfill existing stock_transfers & items safely
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id, sku, product_name, from_branch_id, transfer_qty, status "
            "FROM stock_transfers ORDER BY id ASC"
        )
    ).mappings().all()

    for idx, row in enumerate(rows, start=1):
        tr_id = row['id']
        tr_num = f"TR-2026-{idx:04d}"
        biz_id = conn.execute(
            sa.text("SELECT business_id FROM branches WHERE id = :bid"),
            {"bid": row['from_branch_id']},
        ).scalar()

        product_row = conn.execute(
            sa.text(
                "SELECT id, sku, unit_of_measurement FROM products "
                "WHERE lower(sku) = lower(:sku) "
                "AND (:biz_id IS NULL OR business_id = :biz_id) "
                "LIMIT 1"
            ),
            {"sku": row['sku'], "biz_id": biz_id},
        ).mappings().first()

        is_invalid = product_row is None
        validation_error = (
            f"Invalid test record: SKU '{row['sku']}' was not found in the workspace product catalog and requires manual review."
            if is_invalid
            else None
        )
        matched_product_id = product_row['id'] if product_row is not None else None
        matched_uom = product_row['unit_of_measurement'] if product_row is not None else 'pcs'

        conn.execute(
            sa.text(
                "UPDATE stock_transfers SET "
                "transfer_number = :tr_num, "
                "business_id = :biz_id, "
                "product_id = :prod_id, "
                "is_invalid = :is_invalid, "
                "validation_error = :val_err "
                "WHERE id = :tr_id"
            ),
            {
                "tr_num": tr_num,
                "biz_id": biz_id,
                "prod_id": matched_product_id,
                "is_invalid": is_invalid,
                "val_err": validation_error,
                "tr_id": tr_id,
            },
        )
        conn.execute(
            sa.text(
                "INSERT INTO stock_transfer_items "
                "(transfer_id, product_id, sku, product_name, unit_of_measurement, requested_qty, dispatched_qty, received_qty) "
                "VALUES (:tr_id, :prod_id, :sku, :pname, :uom, :qty, 0, 0)"
            ),
            {
                "tr_id": tr_id,
                "prod_id": matched_product_id,
                "sku": row['sku'],
                "pname": row['product_name'],
                "uom": matched_uom,
                "qty": row['transfer_qty'],
            },
        )

    op.alter_column('stock_transfers', 'transfer_number', nullable=False)
    op.create_index(op.f('ix_stock_transfers_business_id'), 'stock_transfers', ['business_id'], unique=False)
    op.create_index(op.f('ix_stock_transfers_product_id'), 'stock_transfers', ['product_id'], unique=False)
    op.create_index(op.f('ix_stock_transfers_status'), 'stock_transfers', ['status'], unique=False)
    op.create_index(op.f('ix_stock_transfers_transfer_number'), 'stock_transfers', ['transfer_number'], unique=True)

    op.create_check_constraint('ck_transfer_qty_positive', 'stock_transfers', 'transfer_qty > 0')
    op.create_check_constraint('ck_transfer_dispatched_non_negative', 'stock_transfers', 'dispatched_qty >= 0')
    op.create_check_constraint('ck_transfer_received_non_negative', 'stock_transfers', 'received_qty >= 0')
    op.create_check_constraint('ck_transfer_distinct_branches', 'stock_transfers', 'from_branch_id <> to_branch_id')

    op.create_foreign_key('fk_stock_transfers_business_id', 'stock_transfers', 'workspace_businesses', ['business_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('fk_stock_transfers_product_id', 'stock_transfers', 'products', ['product_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_created_by', 'stock_transfers', 'users', ['created_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_submitted_by', 'stock_transfers', 'users', ['submitted_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_rejected_by', 'stock_transfers', 'users', ['rejected_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_dispatched_by', 'stock_transfers', 'users', ['dispatched_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_received_by', 'stock_transfers', 'users', ['received_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_stock_transfers_cancelled_by', 'stock_transfers', 'users', ['cancelled_by_user_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_stock_transfers_cancelled_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_received_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_dispatched_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_rejected_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_submitted_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_created_by', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_product_id', 'stock_transfers', type_='foreignkey')
    op.drop_constraint('fk_stock_transfers_business_id', 'stock_transfers', type_='foreignkey')

    op.drop_constraint('ck_transfer_distinct_branches', 'stock_transfers', type_='check')
    op.drop_constraint('ck_transfer_received_non_negative', 'stock_transfers', type_='check')
    op.drop_constraint('ck_transfer_dispatched_non_negative', 'stock_transfers', type_='check')
    op.drop_constraint('ck_transfer_qty_positive', 'stock_transfers', type_='check')

    op.drop_index(op.f('ix_stock_transfers_transfer_number'), table_name='stock_transfers')
    op.drop_index(op.f('ix_stock_transfers_status'), table_name='stock_transfers')
    op.drop_index(op.f('ix_stock_transfers_product_id'), table_name='stock_transfers')
    op.drop_index(op.f('ix_stock_transfers_business_id'), table_name='stock_transfers')

    op.drop_column('stock_transfers', 'cancelled_at')
    op.drop_column('stock_transfers', 'received_at')
    op.drop_column('stock_transfers', 'dispatched_at')
    op.drop_column('stock_transfers', 'rejected_at')
    op.drop_column('stock_transfers', 'submitted_at')
    op.drop_column('stock_transfers', 'updated_at')
    op.drop_column('stock_transfers', 'created_at')
    op.drop_column('stock_transfers', 'receipt_notes')
    op.drop_column('stock_transfers', 'cancellation_reason')
    op.drop_column('stock_transfers', 'rejection_reason')
    op.drop_column('stock_transfers', 'cancelled_by_user_id')
    op.drop_column('stock_transfers', 'received_by_user_id')
    op.drop_column('stock_transfers', 'dispatched_by_user_id')
    op.drop_column('stock_transfers', 'rejected_by_user_id')
    op.drop_column('stock_transfers', 'submitted_by_user_id')
    op.drop_column('stock_transfers', 'created_by_user_id')
    op.drop_column('stock_transfers', 'validation_error')
    op.drop_column('stock_transfers', 'is_invalid')
    op.drop_column('stock_transfers', 'notes')
    op.drop_column('stock_transfers', 'received_qty')
    op.drop_column('stock_transfers', 'dispatched_qty')
    op.drop_column('stock_transfers', 'product_id')
    op.drop_column('stock_transfers', 'business_id')
    op.drop_column('stock_transfers', 'transfer_number')

    op.drop_index(op.f('ix_stock_transfer_items_transfer_id'), table_name='stock_transfer_items')
    op.drop_index(op.f('ix_stock_transfer_items_sku'), table_name='stock_transfer_items')
    op.drop_index(op.f('ix_stock_transfer_items_product_id'), table_name='stock_transfer_items')
    op.drop_table('stock_transfer_items')
