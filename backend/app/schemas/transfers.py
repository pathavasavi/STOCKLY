from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StockTransferBranchOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    city: str
    region: str
    is_active: bool
    verification_status: str


class StockTransferSourceProductOut(BaseModel):
    product_id: int
    sku: str
    barcode: str
    product_name: str
    category: str
    unit_of_measurement: str
    available_quantity: int
    minimum_stock_level: int
    reorder_level: int


class StockTransferItemIn(BaseModel):
    product_id: Optional[int] = Field(default=None, ge=1)
    sku: Optional[str] = Field(default=None, min_length=1, max_length=64)
    requested_qty: int = Field(..., ge=1, le=100000)

    @model_validator(mode="after")
    def validate_product_ref(self) -> "StockTransferItemIn":
        if self.product_id is None and not (self.sku and self.sku.strip()):
            raise ValueError("Specify product_id or sku for each transfer line item")
        return self


class StockTransferCreateRequest(BaseModel):
    from_branch_id: str = Field(..., min_length=2, max_length=32)
    to_branch_id: str = Field(..., min_length=2, max_length=32)
    priority: str = Field(default="Medium", pattern=r"^(High|Medium|Low)$")
    estimated_transit_days: int = Field(default=2, ge=1, le=60)
    impact_note: str = Field(default="", max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=1000)
    submit_for_approval: bool = False
    items: List[StockTransferItemIn] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_branches(self) -> "StockTransferCreateRequest":
        if self.from_branch_id.strip() == self.to_branch_id.strip():
            raise ValueError("Source and destination branches must be different")
        seen_products: set[int] = set()
        seen_skus: set[str] = set()
        for item in self.items:
            if item.product_id is not None:
                if item.product_id in seen_products:
                    raise ValueError(f"Duplicate product_id {item.product_id} in transfer items")
                seen_products.add(item.product_id)
            elif item.sku is not None:
                norm = item.sku.strip().lower()
                if norm in seen_skus:
                    raise ValueError(f"Duplicate SKU '{item.sku}' in transfer items")
                seen_skus.add(norm)
        return self


class StockTransferRejectRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=500)


class StockTransferCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class StockTransferReceiveItemIn(BaseModel):
    transfer_item_id: int = Field(..., ge=1)
    quantity_received: int = Field(..., ge=0, le=100000)


class StockTransferReceiveRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=500)
    items: Optional[List[StockTransferReceiveItemIn]] = None


class StockTransferItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: Optional[int] = None
    sku: str
    product_name: str
    unit_of_measurement: str
    requested_qty: int
    dispatched_qty: int
    received_qty: int
    remaining_to_receive_qty: int


class StockTransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    transfer_number: str
    business_id: Optional[int] = None
    product_id: Optional[int] = None
    sku: str
    product_name: str
    from_branch_id: str
    from_branch_name: str
    from_branch_surplus: int
    to_branch_id: str
    to_branch_name: str
    to_branch_deficit: int
    transfer_qty: int
    dispatched_qty: int
    received_qty: int
    estimated_transit_days: int
    impact_note: str
    notes: Optional[str] = None
    priority: str
    status: str
    is_invalid: bool
    validation_error: Optional[str] = None
    rejection_reason: Optional[str] = None
    cancellation_reason: Optional[str] = None
    receipt_notes: Optional[str] = None

    created_by_name: Optional[str] = None
    submitted_by_name: Optional[str] = None
    approved_by_name: Optional[str] = None
    rejected_by_name: Optional[str] = None
    dispatched_by_name: Optional[str] = None
    received_by_name: Optional[str] = None
    cancelled_by_name: Optional[str] = None

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None
    dispatched_at: Optional[datetime] = None
    received_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None

    items: List[StockTransferItemOut] = Field(default_factory=list)
