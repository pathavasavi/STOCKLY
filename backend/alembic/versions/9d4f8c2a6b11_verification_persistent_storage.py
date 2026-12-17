"""verification_persistent_storage

Revision ID: 9d4f8c2a6b11
Revises: 7c41f9b2a1e3
Create Date: 2026-12-11 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9d4f8c2a6b11"
down_revision: Union[str, Sequence[str], None] = "7c41f9b2a1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "verification_documents",
        sa.Column(
            "storage_backend",
            sa.String(length=24),
            server_default="local",
            nullable=False,
        ),
    )
    op.add_column(
        "verification_documents",
        sa.Column("storage_key", sa.String(length=500), nullable=True),
    )
    op.create_index(
        op.f("ix_verification_documents_storage_backend"),
        "verification_documents",
        ["storage_backend"],
        unique=False,
    )

    op.execute(
        sa.text(
            """
            UPDATE verification_documents
            SET storage_key = substring(storage_path FROM '^.*/uploads/(.+)$')
            WHERE storage_key IS NULL
              AND storage_path ~ '^.*/uploads/.+$'
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_verification_documents_storage_backend"),
        table_name="verification_documents",
    )
    op.drop_column("verification_documents", "storage_key")
    op.drop_column("verification_documents", "storage_backend")
