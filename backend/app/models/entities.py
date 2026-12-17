from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.rbac import Role
from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    manager_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sqft: Mapped[int] = mapped_column(Integer, nullable=False, default=10000)
    staff_count: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Optimal")
    inventory_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sku_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_target: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sales_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    gross_margin_pct: Mapped[float] = mapped_column(Float, nullable=False, default=28.0)
    growth_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    avg_order_value: Mapped[int] = mapped_column(Integer, nullable=False, default=4500)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    street_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="Approved",
        server_default="Approved",
        index=True,
    )
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_storefront_doc_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    users: Mapped[List["User"]] = relationship("User", back_populates="branch")
    business: Mapped[Optional["WorkspaceBusiness"]] = relationship(
        "WorkspaceBusiness", back_populates="branches"
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(
        SqlEnum(Role, name="user_role", values_callable=lambda obj: [e.value for e in obj]),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[str]] = mapped_column(
        String(32),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    branch: Mapped[Optional["Branch"]] = relationship("Branch", back_populates="users")
    business: Mapped[Optional["WorkspaceBusiness"]] = relationship(
        "WorkspaceBusiness",
        foreign_keys=[business_id],
        back_populates="users",
    )
    sessions: Mapped[List["UserSession"]] = relationship(
        "UserSession", back_populates="user", cascade="all, delete-orphan"
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped["User"] = relationship("User", back_populates="sessions")


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        Index(
            "uq_suppliers_business_code",
            "business_id",
            "code",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False, index=True)
    contact_person: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    default_lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    supplier_products: Mapped[List["SupplierProduct"]] = relationship(
        "SupplierProduct", back_populates="supplier", cascade="all, delete-orphan"
    )
    purchase_orders: Mapped[List["PurchaseOrder"]] = relationship(
        "PurchaseOrder", back_populates="supplier_rel"
    )


class SupplierProduct(Base):
    __tablename__ = "supplier_products"
    __table_args__ = (
        UniqueConstraint("supplier_id", "product_id", name="uq_supplier_product"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    lead_time_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_preferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    supplier: Mapped["Supplier"] = relationship("Supplier", back_populates="supplier_products")
    product: Mapped["Product"] = relationship("Product")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    po_number: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(48), nullable=False)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_name: Mapped[str] = mapped_column(String(120), nullable=False)
    supplier_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    supplier: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    total_cost: Mapped[int] = mapped_column(Integer, nullable=False)
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Draft", index=True)
    order_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default="now()"
    )
    expected_delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    eta_date: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="Manual")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    received_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    received_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default="now()", onupdate=utc_now
    )

    supplier_rel: Mapped[Optional["Supplier"]] = relationship(
        "Supplier", back_populates="purchase_orders"
    )
    created_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[created_by_user_id]
    )
    approved_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[approved_by_user_id]
    )
    received_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[received_by_user_id]
    )
    items: Mapped[List["PurchaseOrderItem"]] = relationship(
        "PurchaseOrderItem", back_populates="purchase_order", cascade="all, delete-orphan"
    )
    receipts: Mapped[List["PurchaseReceipt"]] = relationship(
        "PurchaseReceipt", back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        CheckConstraint("ordered_quantity > 0", name="ck_po_item_ordered_positive"),
        CheckConstraint("received_quantity >= 0", name="ck_po_item_received_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_order_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    ordered_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    received_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    line_subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship(
        "PurchaseOrder", back_populates="items"
    )
    product: Mapped[Optional["Product"]] = relationship("Product")


class PurchaseReceipt(Base):
    __tablename__ = "purchase_receipts"
    __table_args__ = (
        UniqueConstraint(
            "purchase_order_id",
            "delivery_reference",
            name="uq_po_delivery_reference",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_order_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    delivery_reference: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    received_by_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    allow_over_receipt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    purchase_order: Mapped["PurchaseOrder"] = relationship(
        "PurchaseOrder", back_populates="receipts"
    )
    received_by: Mapped["User"] = relationship("User")
    items: Mapped[List["PurchaseReceiptItem"]] = relationship(
        "PurchaseReceiptItem", back_populates="receipt", cascade="all, delete-orphan"
    )


class PurchaseReceiptItem(Base):
    __tablename__ = "purchase_receipt_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receipt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("purchase_receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    po_item_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("purchase_order_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity_received: Mapped[int] = mapped_column(Integer, nullable=False)

    receipt: Mapped["PurchaseReceipt"] = relationship(
        "PurchaseReceipt", back_populates="items"
    )


class StockTransfer(Base):
    __tablename__ = "stock_transfers"
    __table_args__ = (
        CheckConstraint("transfer_qty > 0", name="ck_transfer_qty_positive"),
        CheckConstraint(
            "dispatched_qty >= 0", name="ck_transfer_dispatched_non_negative"
        ),
        CheckConstraint(
            "received_qty >= 0", name="ck_transfer_received_non_negative"
        ),
        CheckConstraint(
            "from_branch_id <> to_branch_id", name="ck_transfer_distinct_branches"
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    transfer_number: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    sku: Mapped[str] = mapped_column(String(48), nullable=False)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    from_branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_branch_name: Mapped[str] = mapped_column(String(120), nullable=False)
    from_branch_surplus: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    to_branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_branch_name: Mapped[str] = mapped_column(String(120), nullable=False)
    to_branch_deficit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    transfer_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    dispatched_qty: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    received_qty: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    estimated_transit_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    impact_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="Medium")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Draft", index=True
    )
    is_invalid: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    validation_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rejected_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    dispatched_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    received_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    receipt_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default="now()"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default="now()", onupdate=utc_now
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    received_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[created_by_user_id]
    )
    submitted_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[submitted_by_user_id]
    )
    approved_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[approved_by_user_id]
    )
    rejected_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[rejected_by_user_id]
    )
    dispatched_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[dispatched_by_user_id]
    )
    received_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[received_by_user_id]
    )
    cancelled_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[cancelled_by_user_id]
    )

    items: Mapped[List["StockTransferItem"]] = relationship(
        "StockTransferItem", back_populates="transfer", cascade="all, delete-orphan"
    )


class StockTransferItem(Base):
    __tablename__ = "stock_transfer_items"
    __table_args__ = (
        CheckConstraint("requested_qty > 0", name="ck_transfer_item_requested_positive"),
        CheckConstraint(
            "dispatched_qty >= 0", name="ck_transfer_item_dispatched_non_negative"
        ),
        CheckConstraint(
            "received_qty >= 0", name="ck_transfer_item_received_non_negative"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transfer_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("stock_transfers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    unit_of_measurement: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pcs", server_default="pcs"
    )
    requested_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    dispatched_qty: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    received_qty: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    transfer: Mapped["StockTransfer"] = relationship("StockTransfer", back_populates="items")
    product: Mapped[Optional["Product"]] = relationship("Product")


class PosBill(Base):
    __tablename__ = "pos_bills"
    __table_args__ = (
        Index(
            "uq_pos_bills_business_idempotency_key",
            "business_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL AND idempotency_key IS NOT NULL"),
            sqlite_where=text("business_id IS NOT NULL AND idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bill_number: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey(
            "workspace_businesses.id",
            name="fk_pos_bills_business_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cashier_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    cashier_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Walk-in Customer")
    customer_phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False, default="UPI")
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0.0, server_default="0.00"
    )
    tax_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Paid", index=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    branch: Mapped["Branch"] = relationship("Branch")
    items: Mapped[List["PosBillItem"]] = relationship(
        "PosBillItem", back_populates="bill", cascade="all, delete-orphan"
    )


class PosBillItem(Base):
    __tablename__ = "pos_bill_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("pos_bills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sku: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    cost_price_at_sale: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    discount_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0.0, server_default="0.00"
    )
    tax_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0.0, server_default="0.00"
    )
    net_sales_amount: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    line_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)

    bill: Mapped["PosBill"] = relationship("PosBill", back_populates="items")
    product: Mapped[Optional["Product"]] = relationship("Product")


class MovementType(str, Enum):
    OPENING_STOCK = "opening_stock"
    PURCHASE_RECEIVED = "purchase_received"
    SALE = "sale"
    STOCK_ADJUSTMENT = "stock_adjustment"
    TRANSFER_OUT = "transfer_out"
    TRANSFER_IN = "transfer_in"
    RETURN = "return"
    WASTAGE_EXPIRY = "wastage_expiry"


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("cost_price >= 0", name="ck_products_cost_price_non_negative"),
        CheckConstraint("selling_price > 0", name="ck_products_selling_price_positive"),
        CheckConstraint(
            "tax_percentage >= 0 AND tax_percentage <= 100",
            name="ck_products_tax_percentage_range",
        ),
        Index(
            "uq_products_business_sku",
            "business_id",
            "sku",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
        Index(
            "uq_products_business_barcode",
            "business_id",
            "barcode",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    barcode: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    brand: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_of_measurement: Mapped[str] = mapped_column(String(32), nullable=False, default="pcs")
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("12.00")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    branch_inventories: Mapped[List["BranchInventory"]] = relationship(
        "BranchInventory", back_populates="product", cascade="all, delete-orphan"
    )
    stock_movements: Mapped[List["StockMovement"]] = relationship(
        "StockMovement", back_populates="product"
    )


class BranchInventory(Base):
    __tablename__ = "branch_inventories"
    __table_args__ = (
        UniqueConstraint("branch_id", "product_id", name="uq_branch_inventory_branch_product"),
        CheckConstraint("available_quantity >= 0", name="ck_branch_inventory_non_negative"),
        CheckConstraint("minimum_stock_level >= 0", name="ck_branch_inventory_min_non_negative"),
        CheckConstraint("reorder_level >= 0", name="ck_branch_inventory_reorder_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    minimum_stock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    branch: Mapped["Branch"] = relationship("Branch")
    product: Mapped["Product"] = relationship("Product", back_populates="branch_inventories")


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_before: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_type: Mapped[MovementType] = mapped_column(
        SqlEnum(
            MovementType,
            name="stock_movement_type",
            values_callable=lambda obj: [e.value for e in obj],
        ),
        nullable=False,
        index=True,
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reference_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    product: Mapped["Product"] = relationship("Product", back_populates="stock_movements")
    branch: Mapped["Branch"] = relationship("Branch")
    user: Mapped["User"] = relationship("User")


class AppSettings(Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        unique=True,
        nullable=True,
        index=True,
    )
    safety_cover_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    auto_draft_festival_pos: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    default_tax_rate_pct: Mapped[float] = mapped_column(Float, nullable=False, default=12.0)
    safety_service_level_z: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.65, server_default="1.65"
    )
    default_lead_time_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    default_lead_time_std_days: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0, server_default="1.0"
    )
    excess_stock_days_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default="60"
    )
    expiry_warning_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    expiry_critical_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7, server_default="7"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class Festival(Base):
    __tablename__ = "festivals"
    __table_args__ = (
        CheckConstraint("alert_lead_days >= 1 AND alert_lead_days <= 120", name="ck_festival_lead_days_range"),
        CheckConstraint("default_uplift_pct >= 0 AND default_uplift_pct <= 500", name="ck_festival_uplift_range"),
        Index(
            "uq_festivals_global_code",
            "code",
            unique=True,
            postgresql_where=text("business_id IS NULL"),
        ),
        Index(
            "uq_festivals_business_code",
            "business_id",
            "code",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    festival_category: Mapped[str] = mapped_column(String(64), nullable=False, default="Cultural & Religious")
    region: Mapped[str] = mapped_column(String(120), nullable=False, default="All India")
    alert_lead_days: Mapped[int] = mapped_column(Integer, nullable=False, default=21)
    default_uplift_pct: Mapped[float] = mapped_column(Float, nullable=False, default=35.0)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    occurrences: Mapped[List["FestivalOccurrence"]] = relationship(
        "FestivalOccurrence", back_populates="festival", cascade="all, delete-orphan"
    )
    category_mappings: Mapped[List["FestivalCategoryMapping"]] = relationship(
        "FestivalCategoryMapping", back_populates="festival", cascade="all, delete-orphan"
    )


class FestivalOccurrence(Base):
    __tablename__ = "festival_occurrences"
    __table_args__ = (
        Index(
            "uq_festival_occ_global_year",
            "festival_id",
            "year",
            unique=True,
            postgresql_where=text("business_id IS NULL"),
        ),
        Index(
            "uq_festival_occ_business_year",
            "festival_id",
            "business_id",
            "year",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    festival_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("festivals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    festival_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    festival: Mapped["Festival"] = relationship("Festival", back_populates="occurrences")
    updated_by: Mapped[Optional["User"]] = relationship("User")


class FestivalCategoryMapping(Base):
    __tablename__ = "festival_category_mappings"
    __table_args__ = (
        Index(
            "uq_festival_cat_global",
            "festival_id",
            "category_name",
            unique=True,
            postgresql_where=text("business_id IS NULL"),
        ),
        Index(
            "uq_festival_cat_business",
            "festival_id",
            "business_id",
            "category_name",
            unique=True,
            postgresql_where=text("business_id IS NOT NULL"),
        ),
        CheckConstraint("expected_uplift_pct >= 0 AND expected_uplift_pct <= 500", name="ck_fcm_uplift_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    festival_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("festivals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    expected_uplift_pct: Mapped[float] = mapped_column(Float, nullable=False, default=35.0)
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="High")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    festival: Mapped["Festival"] = relationship("Festival", back_populates="category_mappings")
    updated_by: Mapped[Optional["User"]] = relationship("User")


class WorkspaceBusiness(Base):
    __tablename__ = "workspace_businesses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_wb_owner_user"),
        nullable=True,
        index=True,
    )
    business_name: Mapped[str] = mapped_column(String(160), nullable=False)
    trade_name: Mapped[str] = mapped_column(String(160), nullable=False)
    registration_number: Mapped[str] = mapped_column(String(80), nullable=False)
    business_category: Mapped[str] = mapped_column(
        String(80), nullable=False, default="Multi-Category Retail"
    )
    registered_address: Mapped[str] = mapped_column(Text, nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False)
    challenge_code: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Pending", index=True
    )
    reviewer_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_wb_reviewer_user"),
        nullable=True,
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    owner: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[owner_user_id]
    )
    reviewed_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[reviewed_by_user_id]
    )
    users: Mapped[List["User"]] = relationship(
        "User", foreign_keys="User.business_id", back_populates="business"
    )
    branches: Mapped[List["Branch"]] = relationship(
        "Branch", back_populates="business"
    )
    documents: Mapped[List["VerificationDocument"]] = relationship(
        "VerificationDocument", back_populates="business", cascade="all, delete-orphan"
    )


class VerificationDocument(Base):
    __tablename__ = "verification_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("workspace_businesses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    branch_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=True, index=True
    )
    uploaded_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_backend: Mapped[str] = mapped_column(
        String(24), nullable=False, default="local", server_default="local", index=True
    )
    storage_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    phash_hex: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    ahash_hex: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    crop_phash_hex: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    image_width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    image_height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    quality_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Valid")
    duplicate_status: Mapped[str] = mapped_column(String(40), nullable=False, default="Unique")
    duplicate_match_info: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    challenge_code_expected: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    challenge_code_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_check_passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    ai_check_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    suspicious_flags: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Pending", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    business: Mapped[Optional["WorkspaceBusiness"]] = relationship(
        "WorkspaceBusiness", back_populates="documents"
    )
    branch: Mapped[Optional["Branch"]] = relationship("Branch")
    uploaded_by: Mapped[Optional["User"]] = relationship("User")


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"
    __table_args__ = (
        UniqueConstraint(
            "branch_id",
            "product_id",
            "batch_number",
            name="uq_inventory_batch_branch_prod_num",
        ),
        CheckConstraint("quantity_remaining >= 0", name="ck_inventory_batch_qty_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    branch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    quantity_remaining: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    source_po_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", server_default="active", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    branch: Mapped["Branch"] = relationship("Branch")
    product: Mapped["Product"] = relationship("Product")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index(
            "uq_notifications_active_dedup_key",
            "dedup_key",
            unique=True,
            postgresql_where=text("status = 'active' AND dedup_key IS NOT NULL"),
            sqlite_where=text("status = 'active' AND dedup_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("workspace_businesses.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    branch_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("branches.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target_role: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(
        String(24), nullable=False, default="medium", server_default="medium", index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(96), nullable=True)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(180), nullable=True, index=True)
    explanation_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="rule_based", server_default="rule_based"
    )
    explanation_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", server_default="active", index=True
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    branch: Mapped[Optional["Branch"]] = relationship("Branch")

