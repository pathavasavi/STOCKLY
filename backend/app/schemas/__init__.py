from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.core.rbac import Role
from app.models.entities import MovementType


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=255, description="Email or username")
    password: str = Field(..., min_length=1, max_length=255)


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    city: str
    region: str
    manager_name: str
    sqft: int
    staff_count: int
    status: str
    inventory_value: Optional[int] = None
    sku_count: int
    monthly_target: int
    sales_share: float
    gross_margin_pct: Optional[float] = None
    growth_pct: float
    avg_order_value: int
    is_active: bool
    business_id: Optional[int] = None
    street_address: Optional[str] = None
    verification_status: str = "Approved"
    photo_url: Optional[str] = None


class BranchCreateRequest(BaseModel):
    id: str = Field(..., min_length=2, max_length=32, pattern=r"^[a-z0-9-]+$")
    code: str = Field(..., min_length=2, max_length=24)
    name: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=120)
    region: str = Field(..., min_length=2, max_length=64)
    manager_name: str = Field(..., min_length=2, max_length=120)
    sqft: int = Field(default=10000, ge=500)
    staff_count: int = Field(default=20, ge=1)
    monthly_target: int = Field(default=2500000, ge=0)


class UserProfileOut(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: Role
    role_label: str
    branch_id: Optional[str] = None
    branch_name: Optional[str] = None
    branch_code: Optional[str] = None
    business_id: Optional[int] = None
    business_name: Optional[str] = None
    workspace_status: str = "Approved"
    is_active: bool
    permissions: List[str]
    allowed_sections: List[str]
    default_section: str
    last_login_at: Optional[datetime] = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserProfileOut


class UserListItemOut(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: Role
    role_label: str
    branch_id: Optional[str] = None
    branch_code: Optional[str] = None
    branch_name: Optional[str] = None
    business_id: Optional[int] = None
    is_active: bool
    last_login_at: Optional[datetime] = None
    created_at: datetime


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: Role
    branch_id: Optional[str] = None


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    email: Optional[EmailStr] = None
    role: Optional[Role] = None
    branch_id: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class UserResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class UserResetPasswordResponse(BaseModel):
    id: int
    username: str
    email: str
    temporary_password: Optional[str] = None
    message: str


class PurchaseOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    po_number: str
    sku: str
    product_name: str
    branch_id: str
    branch_name: str
    supplier: str
    quantity: int
    total_cost: int
    status: str
    eta_date: str
    source: str
    created_at: datetime


class PurchaseOrderCreateRequest(BaseModel):
    sku: str = Field(..., min_length=2, max_length=48)
    product_name: str = Field(..., min_length=2, max_length=180)
    branch_id: str = Field(..., min_length=2, max_length=32)
    supplier: str = Field(..., min_length=2, max_length=120)
    quantity: int = Field(..., ge=1)
    unit_cost: int = Field(..., ge=1)
    eta_date: str = Field(default="Dec 04, 2026", min_length=2, max_length=32)
    source: str = Field(default="Manual", min_length=2, max_length=32)


class PurchaseOrderStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., pattern=r"^(Draft|Submitted|In Transit|Received)$")


class StockTransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sku: str
    product_name: str
    from_branch_id: str
    from_branch_name: str
    from_branch_surplus: int
    to_branch_id: str
    to_branch_name: str
    to_branch_deficit: int
    transfer_qty: int
    estimated_transit_days: int
    impact_note: str
    priority: str
    status: str


class PosBillItemIn(BaseModel):
    product_id: Optional[int] = Field(default=None, ge=1)
    sku: str = Field(..., min_length=1, max_length=48)
    product_name: str = Field(..., min_length=1, max_length=180)
    quantity: int = Field(..., ge=1, le=500)
    unit_price: Optional[float] = Field(default=None, gt=0)
    discount_amount: float = Field(default=0.0, ge=0.0)


class PosBillCreateRequest(BaseModel):
    branch_id: Optional[str] = None
    customer_name: str = Field(default="Walk-in Customer", min_length=1, max_length=120)
    customer_phone: Optional[str] = Field(default=None, max_length=32)
    payment_method: str = Field(default="UPI", pattern=r"^(UPI|Card|Cash)$")
    discount_amount: float = Field(default=0.0, ge=0.0)
    idempotency_key: Optional[str] = Field(default=None, min_length=8, max_length=128)
    items: List[PosBillItemIn] = Field(..., min_length=1)


class PosBillItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: Optional[int] = None
    sku: str
    product_name: str
    category: Optional[str] = None
    quantity: int
    unit_price: float
    cost_price_at_sale: Optional[float] = None
    discount_amount: float = 0.0
    tax_amount: float = 0.0
    net_sales_amount: Optional[float] = None
    line_total: float


class PosBillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    bill_number: str
    branch_id: str
    cashier_user_id: int
    cashier_name: str
    customer_name: str
    customer_phone: Optional[str]
    payment_method: str
    subtotal: float
    discount_amount: float = 0.0
    tax_amount: float
    total_amount: float
    status: str
    idempotency_key: Optional[str] = None
    created_at: datetime
    items: List[PosBillItemOut]


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    safety_cover_days: int
    auto_draft_festival_pos: bool
    default_tax_rate_pct: float
    safety_service_level_z: float = 1.65
    default_lead_time_days: int = 5
    default_lead_time_std_days: float = 1.0
    excess_stock_days_threshold: int = 60
    expiry_warning_days: int = 30
    expiry_critical_days: int = 7
    updated_at: datetime


class SettingsUpdateRequest(BaseModel):
    safety_cover_days: int = Field(..., ge=1, le=30)
    auto_draft_festival_pos: bool
    default_tax_rate_pct: float = Field(default=12.0, ge=0.0, le=28.0)
    safety_service_level_z: float = Field(default=1.65, ge=0.5, le=3.5)
    default_lead_time_days: int = Field(default=5, ge=1, le=90)
    default_lead_time_std_days: float = Field(default=1.0, ge=0.0, le=30.0)
    excess_stock_days_threshold: int = Field(default=60, ge=14, le=365)
    expiry_warning_days: int = Field(default=30, ge=3, le=180)
    expiry_critical_days: int = Field(default=7, ge=1, le=90)


# --- Products & Inventory Schemas ---


class ProductCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=180)
    sku: str = Field(..., min_length=2, max_length=64)
    barcode: str = Field(..., min_length=3, max_length=64)
    category: str = Field(..., min_length=2, max_length=80)
    brand: str = Field(..., min_length=1, max_length=100)
    unit_of_measurement: str = Field(default="pcs", min_length=1, max_length=32)
    cost_price: float = Field(..., ge=0)
    selling_price: float = Field(..., gt=0)
    tax_percentage: float = Field(default=12.0, ge=0, le=100)
    status: str = Field(default="active", pattern=r"^(active|inactive)$")
    initial_stock: Optional[Dict[str, int]] = None
    minimum_stock_level: int = Field(default=10, ge=0)
    reorder_level: int = Field(default=25, ge=0)

    @model_validator(mode="after")
    def validate_prices_and_stock(self) -> "ProductCreateRequest":
        if self.selling_price < self.cost_price:
            raise ValueError("Selling price cannot be lower than cost price")
        if self.initial_stock:
            for branch_id, qty in self.initial_stock.items():
                if qty < 0:
                    raise ValueError(f"Initial stock for branch '{branch_id}' cannot be negative")
        return self


class ProductUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    sku: Optional[str] = Field(default=None, min_length=2, max_length=64)
    barcode: Optional[str] = Field(default=None, min_length=3, max_length=64)
    category: Optional[str] = Field(default=None, min_length=2, max_length=80)
    brand: Optional[str] = Field(default=None, min_length=1, max_length=100)
    unit_of_measurement: Optional[str] = Field(default=None, min_length=1, max_length=32)
    cost_price: Optional[float] = Field(default=None, ge=0)
    selling_price: Optional[float] = Field(default=None, gt=0)
    tax_percentage: Optional[float] = Field(default=None, ge=0, le=100)
    status: Optional[str] = Field(default=None, pattern=r"^(active|inactive)$")


class ProductOut(BaseModel):
    id: int
    name: str
    sku: str
    barcode: str
    category: str
    brand: str
    unit_of_measurement: str
    cost_price: Optional[float] = None
    selling_price: float
    tax_percentage: float
    status: str
    total_stock: Optional[int] = None
    branch_stock: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class ProductListResponse(BaseModel):
    items: List[ProductOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    categories: List[str]


class ProductBranchStockOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    available_quantity: int
    minimum_stock_level: int
    reorder_level: int
    stock_state: str
    stock_value: Optional[float] = None
    last_updated_at: datetime


class ProductDetailOut(ProductOut):
    branch_stocks: List[ProductBranchStockOut]


class InventoryItemOut(BaseModel):
    id: int
    branch_id: str
    branch_code: str
    branch_name: str
    product_id: int
    sku: str
    barcode: str
    product_name: str
    category: str
    brand: str
    unit_of_measurement: str
    product_status: str
    cost_price: Optional[float] = None
    selling_price: float
    available_quantity: int
    minimum_stock_level: int
    reorder_level: int
    stock_value: Optional[float] = None
    stock_state: str
    last_updated_at: datetime


class InventorySummaryOut(BaseModel):
    total_skus: int
    total_units: int
    total_stock_value: Optional[float] = None
    low_stock_count: int
    out_of_stock_count: int


class InventoryListResponse(BaseModel):
    items: List[InventoryItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    summary: InventorySummaryOut


class ConsolidatedBranchStockOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    available_quantity: int
    minimum_stock_level: int
    reorder_level: int
    stock_value: Optional[float] = None
    stock_state: str
    last_updated_at: datetime


class ConsolidatedInventoryItemOut(BaseModel):
    product_id: int
    sku: str
    barcode: str
    product_name: str
    category: str
    brand: str
    unit_of_measurement: str
    product_status: str
    cost_price: Optional[float] = None
    selling_price: float
    total_quantity: int
    total_stock_value: Optional[float] = None
    branch_count: int
    low_stock_branches: int
    out_of_stock_branches: int
    stock_state: str
    branches: List[ConsolidatedBranchStockOut]


class ConsolidatedInventoryResponse(BaseModel):
    items: List[ConsolidatedInventoryItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    summary: InventorySummaryOut


class StockAdjustRequest(BaseModel):
    branch_id: str = Field(..., min_length=2, max_length=32)
    product_id: int = Field(..., ge=1)
    movement_type: MovementType
    quantity_change: int
    reason: Optional[str] = Field(default=None, max_length=500)
    reference_id: Optional[str] = Field(default=None, max_length=64)
    minimum_stock_level: Optional[int] = Field(default=None, ge=0)
    reorder_level: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_reason_for_manual_types(self) -> "StockAdjustRequest":
        if self.quantity_change == 0:
            raise ValueError("Quantity change must be non-zero")
        if self.movement_type in (
            MovementType.STOCK_ADJUSTMENT,
            MovementType.WASTAGE_EXPIRY,
            MovementType.RETURN,
        ):
            if not self.reason or not self.reason.strip():
                raise ValueError("Reason is required for adjustments, returns, and wastage/expiry")
        if self.movement_type in (
            MovementType.OPENING_STOCK,
            MovementType.PURCHASE_RECEIVED,
            MovementType.TRANSFER_IN,
            MovementType.RETURN,
        ) and self.quantity_change < 0:
            raise ValueError(f"Quantity change must be positive for {self.movement_type.value}")
        if self.movement_type in (
            MovementType.SALE,
            MovementType.TRANSFER_OUT,
            MovementType.WASTAGE_EXPIRY,
        ) and self.quantity_change > 0:
            raise ValueError(f"Quantity change must be negative for {self.movement_type.value}")
        return self


class InventoryThresholdsRequest(BaseModel):
    branch_id: str = Field(..., min_length=2, max_length=32)
    product_id: int = Field(..., ge=1)
    minimum_stock_level: int = Field(..., ge=0)
    reorder_level: int = Field(..., ge=0)


class StockMovementOut(BaseModel):
    id: int
    product_id: int
    sku: str
    product_name: str
    branch_id: str
    branch_code: str
    branch_name: str
    quantity_change: int
    quantity_before: int
    quantity_after: int
    movement_type: MovementType
    movement_label: str
    reason: Optional[str] = None
    reference_id: Optional[str] = None
    user_id: int
    user_name: str
    username: str
    created_at: datetime


class StockMovementListResponse(BaseModel):
    items: List[StockMovementOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class StockAdjustResponse(BaseModel):
    inventory: InventoryItemOut
    movement: StockMovementOut


class InventoryBatchCreateRequest(BaseModel):
    branch_id: str = Field(..., min_length=2, max_length=32)
    product_id: int = Field(..., ge=1)
    batch_number: str = Field(..., min_length=2, max_length=64)
    quantity_remaining: int = Field(..., ge=0)
    received_date: Optional[str] = None
    expiry_date: Optional[str] = None
    source_po_id: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=500)


class InventoryBatchOut(BaseModel):
    id: int
    branch_id: str
    branch_code: str
    branch_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_of_measurement: str
    batch_number: str
    quantity_remaining: int
    received_date: str
    expiry_date: Optional[str] = None
    days_until_expiry: Optional[int] = None
    expiry_status: str
    source_po_id: Optional[str] = None
    notes: Optional[str] = None
    status: str
    created_at: datetime


class ExpiryAlertsResponse(BaseModel):
    scope: str
    as_of_date: str
    warning_days: int
    critical_days: int
    expired_count: int
    expiring_soon_count: int
    approaching_expiry_count: int
    total_tracked_batches: int
    batches_without_expiry: int
    items: List[InventoryBatchOut]
