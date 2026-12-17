"""inventory_intelligence_batches_notifications

Revision ID: c2a7e4f19b30
Revises: 9d4f8c2a6b11
Create Date: 2026-12-13 22:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c2a7e4f19b30"
down_revision: Union[str, Sequence[str], None] = "9d4f8c2a6b11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "app_settings",
        sa.Column("safety_service_level_z", sa.Float(), server_default="1.65", nullable=False),
    )
    op.add_column(
        "app_settings",
        sa.Column("default_lead_time_days", sa.Integer(), server_default="5", nullable=False),
    )
    op.add_column(
        "app_settings",
        sa.Column("default_lead_time_std_days", sa.Float(), server_default="1.0", nullable=False),
    )
    op.add_column(
        "app_settings",
        sa.Column("excess_stock_days_threshold", sa.Integer(), server_default="60", nullable=False),
    )
    op.add_column(
        "app_settings",
        sa.Column("expiry_warning_days", sa.Integer(), server_default="30", nullable=False),
    )
    op.add_column(
        "app_settings",
        sa.Column("expiry_critical_days", sa.Integer(), server_default="7", nullable=False),
    )

    op.create_table(
        "inventory_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("business_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.String(length=32), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("batch_number", sa.String(length=64), nullable=False),
        sa.Column("quantity_remaining", sa.Integer(), nullable=False),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("source_po_id", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity_remaining >= 0", name="ck_inventory_batch_qty_non_negative"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id"], ["workspace_businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_po_id"], ["purchase_orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("branch_id", "product_id", "batch_number", name="uq_inventory_batch_branch_prod_num"),
    )
    op.create_index(op.f("ix_inventory_batches_batch_number"), "inventory_batches", ["batch_number"], unique=False)
    op.create_index(op.f("ix_inventory_batches_branch_id"), "inventory_batches", ["branch_id"], unique=False)
    op.create_index(op.f("ix_inventory_batches_business_id"), "inventory_batches", ["business_id"], unique=False)
    op.create_index(op.f("ix_inventory_batches_expiry_date"), "inventory_batches", ["expiry_date"], unique=False)
    op.create_index(op.f("ix_inventory_batches_product_id"), "inventory_batches", ["product_id"], unique=False)
    op.create_index(op.f("ix_inventory_batches_status"), "inventory_batches", ["status"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("business_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.String(length=32), nullable=True),
        sa.Column("target_role", sa.String(length=32), nullable=True),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=24), server_default="medium", nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=True),
        sa.Column("entity_type", sa.String(length=48), nullable=True),
        sa.Column("entity_id", sa.String(length=96), nullable=True),
        sa.Column("dedup_key", sa.String(length=180), nullable=True),
        sa.Column("explanation_type", sa.String(length=24), server_default="rule_based", nullable=False),
        sa.Column("explanation_summary", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id"], ["workspace_businesses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_notifications_branch_id"), "notifications", ["branch_id"], unique=False)
    op.create_index(op.f("ix_notifications_business_id"), "notifications", ["business_id"], unique=False)
    op.create_index(op.f("ix_notifications_category"), "notifications", ["category"], unique=False)
    op.create_index(op.f("ix_notifications_created_at"), "notifications", ["created_at"], unique=False)
    op.create_index(op.f("ix_notifications_dedup_key"), "notifications", ["dedup_key"], unique=False)
    op.create_index(op.f("ix_notifications_is_read"), "notifications", ["is_read"], unique=False)
    op.create_index(op.f("ix_notifications_severity"), "notifications", ["severity"], unique=False)
    op.create_index(op.f("ix_notifications_status"), "notifications", ["status"], unique=False)
    op.create_index(op.f("ix_notifications_target_role"), "notifications", ["target_role"], unique=False)
    op.create_index(
        "uq_notifications_active_dedup_key",
        "notifications",
        ["dedup_key"],
        unique=True,
        postgresql_where=sa.text("status = 'active' AND dedup_key IS NOT NULL"),
        sqlite_where=sa.text("status = 'active' AND dedup_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_notifications_active_dedup_key", table_name="notifications")
    op.drop_index(op.f("ix_notifications_target_role"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_status"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_severity"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_is_read"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_dedup_key"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_created_at"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_category"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_business_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_branch_id"), table_name="notifications")
    op.drop_table("notifications")

    op.drop_index(op.f("ix_inventory_batches_status"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_product_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_expiry_date"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_business_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_branch_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_batch_number"), table_name="inventory_batches")
    op.drop_table("inventory_batches")

    op.drop_column("app_settings", "expiry_critical_days")
    op.drop_column("app_settings", "expiry_warning_days")
    op.drop_column("app_settings", "excess_stock_days_threshold")
    op.drop_column("app_settings", "default_lead_time_std_days")
    op.drop_column("app_settings", "default_lead_time_days")
    op.drop_column("app_settings", "safety_service_level_z")
