"""multi_business_tenant_isolation

Revision ID: b6e80dd71ad3
Revises: 9bf2d2acf2ab
Create Date: 2026-12-02 20:53:31.331342

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b6e80dd71ad3'
down_revision: Union[str, Sequence[str], None] = '9bf2d2acf2ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Schema updates: add business_id ownership & tenant-scoped uniqueness
    op.add_column('app_settings', sa.Column('business_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_app_settings_business_id'), 'app_settings', ['business_id'], unique=True)
    op.create_foreign_key(
        'fk_app_settings_business_id',
        'app_settings',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.add_column('festival_category_mappings', sa.Column('business_id', sa.Integer(), nullable=True))
    op.drop_constraint(op.f('uq_festival_category'), 'festival_category_mappings', type_='unique')
    op.create_index(op.f('ix_festival_category_mappings_business_id'), 'festival_category_mappings', ['business_id'], unique=False)
    op.create_index(
        'uq_festival_cat_business',
        'festival_category_mappings',
        ['festival_id', 'business_id', 'category_name'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_index(
        'uq_festival_cat_global',
        'festival_category_mappings',
        ['festival_id', 'category_name'],
        unique=True,
        postgresql_where=sa.text('business_id IS NULL'),
    )
    op.create_foreign_key(
        'fk_fcm_business_id',
        'festival_category_mappings',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.add_column('festival_occurrences', sa.Column('business_id', sa.Integer(), nullable=True))
    op.drop_constraint(op.f('uq_festival_year'), 'festival_occurrences', type_='unique')
    op.create_index(op.f('ix_festival_occurrences_business_id'), 'festival_occurrences', ['business_id'], unique=False)
    op.create_index(
        'uq_festival_occ_business_year',
        'festival_occurrences',
        ['festival_id', 'business_id', 'year'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_index(
        'uq_festival_occ_global_year',
        'festival_occurrences',
        ['festival_id', 'year'],
        unique=True,
        postgresql_where=sa.text('business_id IS NULL'),
    )
    op.create_foreign_key(
        'fk_festival_occ_business_id',
        'festival_occurrences',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.add_column('festivals', sa.Column('business_id', sa.Integer(), nullable=True))
    op.drop_index(op.f('ix_festivals_code'), table_name='festivals')
    op.create_index(op.f('ix_festivals_code'), 'festivals', ['code'], unique=False)
    op.create_index(op.f('ix_festivals_business_id'), 'festivals', ['business_id'], unique=False)
    op.create_index(
        'uq_festivals_business_code',
        'festivals',
        ['business_id', 'code'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_index(
        'uq_festivals_global_code',
        'festivals',
        ['code'],
        unique=True,
        postgresql_where=sa.text('business_id IS NULL'),
    )
    op.create_foreign_key(
        'fk_festivals_business_id',
        'festivals',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.add_column('products', sa.Column('business_id', sa.Integer(), nullable=True))
    op.drop_index(op.f('ix_products_barcode'), table_name='products')
    op.create_index(op.f('ix_products_barcode'), 'products', ['barcode'], unique=False)
    op.drop_index(op.f('ix_products_sku'), table_name='products')
    op.create_index(op.f('ix_products_sku'), 'products', ['sku'], unique=False)
    op.create_index(op.f('ix_products_business_id'), 'products', ['business_id'], unique=False)
    op.create_index(
        'uq_products_business_barcode',
        'products',
        ['business_id', 'barcode'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_index(
        'uq_products_business_sku',
        'products',
        ['business_id', 'sku'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_foreign_key(
        'fk_products_business_id',
        'products',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.add_column('suppliers', sa.Column('business_id', sa.Integer(), nullable=True))
    op.drop_index(op.f('ix_suppliers_code'), table_name='suppliers')
    op.create_index(op.f('ix_suppliers_code'), 'suppliers', ['code'], unique=False)
    op.create_index(op.f('ix_suppliers_business_id'), 'suppliers', ['business_id'], unique=False)
    op.create_index(
        'uq_suppliers_business_code',
        'suppliers',
        ['business_id', 'code'],
        unique=True,
        postgresql_where=sa.text('business_id IS NOT NULL'),
    )
    op.create_foreign_key(
        'fk_suppliers_business_id',
        'suppliers',
        'workspace_businesses',
        ['business_id'],
        ['id'],
        ondelete='CASCADE',
    )

    op.execute(
        sa.text(
            """
            UPDATE workspace_businesses
            SET reviewed_by_user_id = NULL
            WHERE reviewed_by_user_id IS NOT NULL
              AND reviewed_by_user_id NOT IN (SELECT id FROM users);
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE workspace_businesses
            SET owner_user_id = NULL
            WHERE owner_user_id IS NOT NULL
              AND owner_user_id NOT IN (SELECT id FROM users);
            """
        )
    )

    op.create_foreign_key(
        'fk_wb_reviewer_user',
        'workspace_businesses',
        'users',
        ['reviewed_by_user_id'],
        ['id'],
        ondelete='SET NULL',
        use_alter=True,
    )
    op.create_foreign_key(
        'fk_wb_owner_user',
        'workspace_businesses',
        'users',
        ['owner_user_id'],
        ['id'],
        ondelete='SET NULL',
        use_alter=True,
    )

    # 2. Safe deterministic backfill (never guess when records have 0 or >1 business associations)
    op.execute(
        sa.text(
            """
            WITH product_biz_links AS (
                SELECT bi.product_id, b.business_id
                FROM branch_inventories bi
                JOIN branches b ON b.id = bi.branch_id
                WHERE b.business_id IS NOT NULL
                UNION
                SELECT pbi.product_id, b.business_id
                FROM pos_bill_items pbi
                JOIN pos_bills pb ON pb.id = pbi.bill_id
                JOIN branches b ON b.id = pb.branch_id
                WHERE pbi.product_id IS NOT NULL AND b.business_id IS NOT NULL
                UNION
                SELECT poi.product_id, b.business_id
                FROM purchase_order_items poi
                JOIN purchase_orders po ON po.id = poi.purchase_order_id
                JOIN branches b ON b.id = po.branch_id
                WHERE poi.product_id IS NOT NULL AND b.business_id IS NOT NULL
                UNION
                SELECT sm.product_id, b.business_id
                FROM stock_movements sm
                JOIN branches b ON b.id = sm.branch_id
                WHERE b.business_id IS NOT NULL
            ),
            unambiguous_products AS (
                SELECT product_id, MIN(business_id) AS biz_id
                FROM product_biz_links
                GROUP BY product_id
                HAVING COUNT(DISTINCT business_id) = 1
            )
            UPDATE products p
            SET business_id = u.biz_id
            FROM unambiguous_products u
            WHERE p.id = u.product_id
              AND p.business_id IS NULL;
            """
        )
    )

    op.execute(
        sa.text(
            """
            WITH supplier_po_links AS (
                SELECT po.supplier_id, b.business_id
                FROM purchase_orders po
                JOIN branches b ON b.id = po.branch_id
                WHERE po.supplier_id IS NOT NULL AND b.business_id IS NOT NULL
                GROUP BY po.supplier_id, b.business_id
            ),
            unambiguous_po_suppliers AS (
                SELECT supplier_id, MIN(business_id) AS biz_id
                FROM supplier_po_links
                GROUP BY supplier_id
                HAVING COUNT(DISTINCT business_id) = 1
            )
            UPDATE suppliers s
            SET business_id = u.biz_id
            FROM unambiguous_po_suppliers u
            WHERE s.id = u.supplier_id
              AND s.business_id IS NULL;
            """
        )
    )

    op.execute(
        sa.text(
            """
            WITH supplier_prod_links AS (
                SELECT
                    sp.supplier_id,
                    COUNT(*) FILTER (WHERE p.business_id IS NULL) AS null_prod_cnt,
                    COUNT(DISTINCT p.business_id) FILTER (WHERE p.business_id IS NOT NULL) AS distinct_biz_cnt,
                    MIN(p.business_id) AS biz_id
                FROM supplier_products sp
                JOIN products p ON p.id = sp.product_id
                GROUP BY sp.supplier_id
            )
            UPDATE suppliers s
            SET business_id = spl.biz_id
            FROM supplier_prod_links spl
            WHERE s.id = spl.supplier_id
              AND s.business_id IS NULL
              AND spl.null_prod_cnt = 0
              AND spl.distinct_biz_cnt = 1;
            """
        )
    )

    op.execute(
        sa.text(
            """
            UPDATE app_settings a
            SET business_id = wb.id
            FROM workspace_businesses wb
            WHERE a.id = 1
              AND a.business_id IS NULL
              AND wb.registration_number = 'CIN-AP-2026-0001'
              AND NOT EXISTS (
                  SELECT 1 FROM app_settings other WHERE other.business_id = wb.id
              );
            """
        )
    )

    op.execute(
        sa.text(
            """
            SELECT setval(
                pg_get_serial_sequence('app_settings', 'id'),
                COALESCE((SELECT MAX(id) FROM app_settings), 1),
                true
            );
            """
        )
    )


def downgrade() -> None:
    op.drop_constraint('fk_wb_owner_user', 'workspace_businesses', type_='foreignkey')
    op.drop_constraint('fk_wb_reviewer_user', 'workspace_businesses', type_='foreignkey')

    op.drop_constraint('fk_suppliers_business_id', 'suppliers', type_='foreignkey')
    op.drop_index('uq_suppliers_business_code', table_name='suppliers', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index(op.f('ix_suppliers_business_id'), table_name='suppliers')
    op.drop_index(op.f('ix_suppliers_code'), table_name='suppliers')
    op.create_index(op.f('ix_suppliers_code'), 'suppliers', ['code'], unique=True)
    op.drop_column('suppliers', 'business_id')

    op.drop_constraint('fk_products_business_id', 'products', type_='foreignkey')
    op.drop_index('uq_products_business_sku', table_name='products', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index('uq_products_business_barcode', table_name='products', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index(op.f('ix_products_business_id'), table_name='products')
    op.drop_index(op.f('ix_products_sku'), table_name='products')
    op.create_index(op.f('ix_products_sku'), 'products', ['sku'], unique=True)
    op.drop_index(op.f('ix_products_barcode'), table_name='products')
    op.create_index(op.f('ix_products_barcode'), 'products', ['barcode'], unique=True)
    op.drop_column('products', 'business_id')

    op.drop_constraint('fk_festivals_business_id', 'festivals', type_='foreignkey')
    op.drop_index('uq_festivals_global_code', table_name='festivals', postgresql_where=sa.text('business_id IS NULL'))
    op.drop_index('uq_festivals_business_code', table_name='festivals', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index(op.f('ix_festivals_business_id'), table_name='festivals')
    op.drop_index(op.f('ix_festivals_code'), table_name='festivals')
    op.create_index(op.f('ix_festivals_code'), 'festivals', ['code'], unique=True)
    op.drop_column('festivals', 'business_id')

    op.drop_constraint('fk_festival_occ_business_id', 'festival_occurrences', type_='foreignkey')
    op.drop_index('uq_festival_occ_global_year', table_name='festival_occurrences', postgresql_where=sa.text('business_id IS NULL'))
    op.drop_index('uq_festival_occ_business_year', table_name='festival_occurrences', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index(op.f('ix_festival_occurrences_business_id'), table_name='festival_occurrences')
    op.create_unique_constraint(op.f('uq_festival_year'), 'festival_occurrences', ['festival_id', 'year'], postgresql_nulls_not_distinct=False)
    op.drop_column('festival_occurrences', 'business_id')

    op.drop_constraint('fk_fcm_business_id', 'festival_category_mappings', type_='foreignkey')
    op.drop_index('uq_festival_cat_global', table_name='festival_category_mappings', postgresql_where=sa.text('business_id IS NULL'))
    op.drop_index('uq_festival_cat_business', table_name='festival_category_mappings', postgresql_where=sa.text('business_id IS NOT NULL'))
    op.drop_index(op.f('ix_festival_category_mappings_business_id'), table_name='festival_category_mappings')
    op.create_unique_constraint(op.f('uq_festival_category'), 'festival_category_mappings', ['festival_id', 'category_name'], postgresql_nulls_not_distinct=False)
    op.drop_column('festival_category_mappings', 'business_id')

    op.drop_constraint('fk_app_settings_business_id', 'app_settings', type_='foreignkey')
    op.drop_index(op.f('ix_app_settings_business_id'), table_name='app_settings')
    op.drop_column('app_settings', 'business_id')
