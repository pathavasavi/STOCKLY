from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class PeriodWindowOut(BaseModel):
    start_date: str
    end_date: str
    previous_start_date: str
    previous_end_date: str
    label: str
    previous_label: str


class SalesMetricsOut(BaseModel):
    net_sales: float
    total_revenue: float
    gross_profit: Optional[float] = None
    gross_margin_pct: Optional[float] = None
    total_orders: int
    average_bill_value: float
    total_units_sold: int
    total_discount: float
    total_tax: float


class SalesDeltasOut(BaseModel):
    net_sales_pct: Optional[float] = None
    gross_profit_pct: Optional[float] = None
    total_orders_pct: Optional[float] = None
    average_bill_value_pct: Optional[float] = None


class LiveInventoryKpisOut(BaseModel):
    inventory_value: Optional[float] = None
    active_skus: int
    low_stock_count: int
    out_of_stock_count: int


class SalesSummaryResponse(BaseModel):
    scope: str
    period: PeriodWindowOut
    current: SalesMetricsOut
    previous: SalesMetricsOut
    deltas: SalesDeltasOut
    profit_basis: str
    estimated_items_count: int
    missing_cost_items_count: int
    inventory: LiveInventoryKpisOut


class SalesTrendPointOut(BaseModel):
    bucket: str
    label: str
    net_sales: float
    total_revenue: float
    gross_profit: Optional[float] = None
    orders: int
    units_sold: int
    target: float


class SalesTrendResponse(BaseModel):
    scope: str
    interval: str
    profit_basis: str
    items: List[SalesTrendPointOut]


class BranchComparisonItemOut(BaseModel):
    branch_id: str
    code: str
    name: str
    city: str
    manager_name: str
    status: str
    net_sales: float
    total_revenue: float
    gross_profit: Optional[float] = None
    gross_margin_pct: Optional[float] = None
    orders_count: int
    average_bill_value: float
    units_sold: int
    target_sales: float
    attainment_pct: float
    best_selling_product: Optional[str] = None
    best_selling_sku: Optional[str] = None
    profit_basis: str


class BranchComparisonResponse(BaseModel):
    scope: str
    period: PeriodWindowOut
    profit_basis: str
    items: List[BranchComparisonItemOut]


class ProductSalesItemOut(BaseModel):
    product_id: Optional[int] = None
    sku: str
    product_name: str
    category: str
    units_sold: int
    net_sales: float
    cogs: Optional[float] = None
    gross_profit: Optional[float] = None
    gross_margin_pct: Optional[float] = None
    avg_selling_price: float
    bills_count: int
    available_stock: int = 0
    reorder_level: int = 0
    profit_is_estimated: bool


class ProductSalesListResponse(BaseModel):
    scope: str
    items: List[ProductSalesItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    profit_basis: str


class CategorySalesItemOut(BaseModel):
    category: str
    units_sold: int
    net_sales: float
    gross_profit: Optional[float] = None
    gross_margin_pct: Optional[float] = None
    share_pct: float
    bills_count: int
    available_stock: int = 0
    reorder_level: int = 0
    profit_is_estimated: bool


class CategorySalesResponse(BaseModel):
    scope: str
    total_net_sales: float
    profit_basis: str
    items: List[CategorySalesItemOut]


class AnalyticsBillItemOut(BaseModel):
    sku: str
    product_name: str
    category: str
    quantity: int
    unit_price: float
    cost_price_at_sale: Optional[float] = None
    discount_amount: float
    tax_amount: float
    net_sales_amount: float
    gross_profit: Optional[float] = None
    profit_is_estimated: bool


class AnalyticsBillOut(BaseModel):
    id: int
    bill_number: str
    branch_id: str
    branch_code: str
    branch_name: str
    cashier_name: str
    customer_name: str
    payment_method: str
    subtotal: float
    discount_amount: float
    tax_amount: float
    net_sales: float
    total_amount: float
    gross_profit: Optional[float] = None
    profit_is_estimated: bool
    status: str
    created_at: datetime
    items: List[AnalyticsBillItemOut]


class AnalyticsBillsResponse(BaseModel):
    scope: str
    items: List[AnalyticsBillOut]
    total: int
    page: int
    page_size: int
    total_pages: int
