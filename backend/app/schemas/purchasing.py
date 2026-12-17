from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.schemas.forecasting import BranchPosFreshnessOut


class SupplierProductLinkIn(BaseModel):
    product_id: int = Field(..., ge=1)
    unit_cost: Optional[float] = Field(default=None, ge=0)
    lead_time_days: Optional[int] = Field(default=None, ge=1, le=90)
    is_preferred: bool = False


class SupplierProductOut(BaseModel):
    id: int
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_cost: Optional[float] = None
    lead_time_days: Optional[int] = None
    is_preferred: bool


class SupplierCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=140)
    contact_person: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=5, max_length=32)
    email: EmailStr
    address: str = Field(..., min_length=3, max_length=500)
    default_lead_time_days: int = Field(default=4, ge=1, le=90)
    status: str = Field(default="active", pattern=r"^(active|inactive)$")
    products: List[SupplierProductLinkIn] = Field(default_factory=list)


class SupplierUpdateRequest(BaseModel):
    code: Optional[str] = Field(default=None, min_length=2, max_length=32)
    name: Optional[str] = Field(default=None, min_length=2, max_length=140)
    contact_person: Optional[str] = Field(default=None, min_length=2, max_length=120)
    phone: Optional[str] = Field(default=None, min_length=5, max_length=32)
    email: Optional[EmailStr] = None
    address: Optional[str] = Field(default=None, min_length=3, max_length=500)
    default_lead_time_days: Optional[int] = Field(default=None, ge=1, le=90)
    status: Optional[str] = Field(default=None, pattern=r"^(active|inactive)$")
    products: Optional[List[SupplierProductLinkIn]] = None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    contact_person: str
    phone: str
    email: str
    address: str
    default_lead_time_days: int
    status: str
    products_count: int = 0
    po_count: int = 0
    total_purchases_amount: Optional[float] = None
    created_at: datetime
    updated_at: datetime


class SupplierListResponse(BaseModel):
    items: List[SupplierOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class SupplierPurchaseHistoryItemOut(BaseModel):
    id: str
    po_number: str
    branch_id: str
    branch_name: str
    order_date: datetime
    expected_delivery_date: Optional[date] = None
    status: str
    total_amount: Optional[float] = None


class SupplierDetailOut(SupplierOut):
    supplied_products: List[SupplierProductOut]
    purchase_history: List[SupplierPurchaseHistoryItemOut]


# --- Purchase Orders ---


class PurchaseOrderItemIn(BaseModel):
    product_id: Optional[int] = Field(default=None, ge=1)
    sku: str = Field(..., min_length=1, max_length=64)
    product_name: str = Field(..., min_length=1, max_length=180)
    ordered_quantity: int = Field(..., ge=1, le=100000)
    unit_cost: Optional[float] = Field(default=None, ge=0)
    tax_percentage: float = Field(default=12.0, ge=0, le=100)
    discount_amount: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def validate_discount(self) -> "PurchaseOrderItemIn":
        if (
            self.unit_cost is not None
            and self.discount_amount > self.ordered_quantity * self.unit_cost
        ):
            raise ValueError(f"Discount for {self.sku} cannot exceed line subtotal")
        return self


class PurchaseOrderCreateV2Request(BaseModel):
    supplier_id: Optional[int] = Field(default=None, ge=1)
    supplier: Optional[str] = Field(default=None, min_length=2, max_length=120)
    branch_id: str = Field(..., min_length=2, max_length=32)
    expected_delivery_date: Optional[date] = None
    eta_date: Optional[str] = Field(default=None, max_length=32)
    source: str = Field(default="Manual", min_length=2, max_length=32)
    discount_amount: float = Field(default=0.0, ge=0)
    notes: Optional[str] = Field(default=None, max_length=1000)
    submit_for_approval: bool = False
    items: Optional[List[PurchaseOrderItemIn]] = None
    # Legacy single-item fields for backward compatibility with existing quick-draft callers
    sku: Optional[str] = Field(default=None, min_length=2, max_length=48)
    product_name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    quantity: Optional[int] = Field(default=None, ge=1)
    unit_cost: Optional[float] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_items_or_legacy(self) -> "PurchaseOrderCreateV2Request":
        if not self.items and not (self.sku and self.product_name and self.quantity and self.unit_cost is not None):
            raise ValueError("Provide at least one purchase order line item")
        if not self.supplier_id and not self.supplier:
            raise ValueError("Specify supplier_id or supplier name")
        return self


class PurchaseOrderUpdateRequest(BaseModel):
    supplier_id: Optional[int] = Field(default=None, ge=1)
    branch_id: Optional[str] = Field(default=None, min_length=2, max_length=32)
    expected_delivery_date: Optional[date] = None
    discount_amount: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = Field(default=None, max_length=1000)
    items: Optional[List[PurchaseOrderItemIn]] = Field(default=None, min_length=1)


class PurchaseOrderRejectRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=500)


class PurchaseOrderItemOut(BaseModel):
    id: int
    product_id: Optional[int] = None
    sku: str
    product_name: str
    ordered_quantity: int
    received_quantity: int
    remaining_quantity: int
    unit_cost: Optional[float] = None
    tax_percentage: float
    discount_amount: Optional[float] = None
    line_subtotal: Optional[float] = None
    line_tax: Optional[float] = None
    line_total: Optional[float] = None


class PurchaseReceiptItemOut(BaseModel):
    po_item_id: int
    sku: str
    quantity_received: int


class PurchaseReceiptOut(BaseModel):
    id: int
    delivery_reference: Optional[str] = None
    received_by_name: str
    received_at: datetime
    notes: Optional[str] = None
    allow_over_receipt: bool
    items: List[PurchaseReceiptItemOut]


class PurchaseOrderSummaryOut(BaseModel):
    id: str
    po_number: str
    sku: str
    product_name: str
    branch_id: str
    branch_name: str
    supplier_id: Optional[int] = None
    supplier: str
    quantity: int
    received_quantity: int
    total_cost: Optional[int] = None
    subtotal_amount: Optional[float] = None
    tax_amount: Optional[float] = None
    discount_amount: Optional[float] = None
    total_amount: Optional[float] = None
    status: str
    order_date: datetime
    expected_delivery_date: Optional[date] = None
    eta_date: str
    source: str
    created_by_name: Optional[str] = None
    approved_by_name: Optional[str] = None
    received_by_name: Optional[str] = None
    created_at: datetime


class PurchaseOrderDetailOut(PurchaseOrderSummaryOut):
    notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    approved_at: Optional[datetime] = None
    received_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    items: List[PurchaseOrderItemOut]
    receipts: List[PurchaseReceiptOut]


class PurchaseOrderListResponse(BaseModel):
    items: List[PurchaseOrderSummaryOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReceiveItemIn(BaseModel):
    po_item_id: int = Field(..., ge=1)
    quantity_received: int = Field(..., ge=1, le=100000)


class PurchaseOrderReceiveRequest(BaseModel):
    delivery_reference: Optional[str] = Field(default=None, max_length=80)
    notes: Optional[str] = Field(default=None, max_length=500)
    allow_over_receipt: bool = False
    items: List[ReceiveItemIn] = Field(..., min_length=1)


# --- Purchase Suggestions ---


class PurchaseSuggestionOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_of_measurement: str
    current_stock: int
    incoming_stock: int
    in_transit_transfer_qty: int = 0
    minimum_stock_level: int
    reorder_level: int
    safety_stock: int = 0
    safety_stock_method: str = "minimum_stock_fallback"
    reorder_point: int = 0
    sales_30d_units: int
    daily_velocity: float
    lead_time_days: int
    lead_time_source: str = "configured_fallback"
    suggested_order_qty: int
    calculation_breakdown: Optional[dict] = None
    preferred_supplier_id: Optional[int] = None
    preferred_supplier_name: Optional[str] = None
    unit_cost: Optional[float] = None
    estimated_purchase_cost: Optional[float] = None
    basis_type: str
    basis_label: str
    reason: str
    severity: str
    actionable: bool = True
    is_paused_stale_pos: bool = False
    recommendation_status: str = "Actionable"
    branch_latest_pos_sale_date: Optional[date] = None
    branch_data_lag_days: Optional[int] = None


class PurchaseSuggestionsResponse(BaseModel):
    scope: str
    as_of_date: Optional[date] = None
    latest_pos_sale_date: Optional[date] = None
    data_lag_days: Optional[int] = None
    is_stale_data: bool = False
    any_branch_stale: bool = False
    any_branch_missing_history: bool = False
    replenishment_paused: bool = False
    stale_data_warning: Optional[str] = None
    actionable_count: int = 0
    paused_stale_count: int = 0
    active_branch_count: int = 0
    fresh_branch_count: int = 0
    stale_branch_count: int = 0
    missing_history_branch_count: int = 0
    branch_freshness: List[BranchPosFreshnessOut] = Field(default_factory=list)
    total: int
    items: List[PurchaseSuggestionOut]
