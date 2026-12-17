import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildLiveLowStockItems,
  computeLiveBusinessInsights,
} from '../src/utils/overviewLiveData.ts';
import type {
  BranchComparisonItem,
  CategorySalesItem,
  SalesSummaryResponse,
} from '../src/types/analytics.ts';
import type { InventoryItemRecord } from '../src/types/inventory.ts';
import type { PurchaseSuggestionRecord } from '../src/types/purchasing.ts';
import type { FestivalDemandAlert } from '../src/types/retail.ts';

function makeInventoryItem(
  overrides: Partial<InventoryItemRecord> = {}
): InventoryItemRecord {
  return {
    id: 1,
    branch_id: 'br-1',
    branch_code: 'MUM-01',
    branch_name: 'Mumbai Central',
    product_id: 101,
    sku: 'SKU-101',
    barcode: '890101',
    product_name: 'Basmati Rice 5kg',
    category: 'Groceries',
    brand: 'Royal',
    unit_of_measurement: 'Bag',
    product_status: 'active',
    cost_price: 420,
    selling_price: 550,
    available_quantity: 0,
    minimum_stock_level: 10,
    reorder_level: 15,
    stock_value: 0,
    stock_state: 'Out of Stock',
    last_updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  };
}

function makeSuggestion(
  overrides: Partial<PurchaseSuggestionRecord> = {}
): PurchaseSuggestionRecord {
  return {
    branch_id: 'br-1',
    branch_code: 'MUM-01',
    branch_name: 'Mumbai Central',
    product_id: 101,
    sku: 'SKU-101',
    product_name: 'Basmati Rice 5kg',
    category: 'Groceries',
    unit_of_measurement: 'Bag',
    current_stock: 0,
    incoming_stock: 0,
    minimum_stock_level: 10,
    reorder_level: 15,
    sales_30d_units: 60,
    daily_velocity: 2,
    lead_time_days: 4,
    suggested_order_qty: 30,
    preferred_supplier_id: 7,
    preferred_supplier_name: 'Metro Wholesale',
    unit_cost: 410,
    estimated_purchase_cost: 12300,
    basis_type: 'demand_forecast',
    basis_label: '30d Sales Velocity',
    reason: 'Stockout risk within lead time',
    severity: 'Critical',
    ...overrides,
  };
}

function makeSummary(
  overrides: Partial<SalesSummaryResponse['current']> = {}
): SalesSummaryResponse {
  return {
    scope: 'all',
    period: {
      date_range: '30d',
      start_date: '2026-11-01',
      end_date: '2026-12-01',
      previous_start_date: '2026-10-01',
      previous_end_date: '2026-10-31',
      label: 'Last 30 Days',
      previous_label: 'Prev 30 Days',
    },
    profit_basis: 'exact',
    estimated_items_count: 0,
    missing_cost_items_count: 0,
    current: {
      net_sales: 0,
      total_revenue: 0,
      gross_profit: 0,
      gross_margin_pct: 0,
      total_orders: 0,
      average_bill_value: 0,
      total_units_sold: 0,
      total_discount: 0,
      total_tax: 0,
      ...overrides,
    },
    previous: {
      net_sales: 0,
      total_revenue: 0,
      gross_profit: 0,
      gross_margin_pct: 0,
      total_orders: 0,
      average_bill_value: 0,
      total_units_sold: 0,
      total_discount: 0,
      total_tax: 0,
    },
    deltas: {
      net_sales_pct: null,
      gross_profit_pct: null,
      total_orders_pct: null,
      average_bill_value_pct: null,
    },
    inventory: {
      inventory_value: 0,
      active_skus: 0,
      low_stock_count: 0,
      out_of_stock_count: 0,
    },
  };
}

test('buildLiveLowStockItems merges inventory and suggestions without duplicates or manager cost leakage', () => {
  const outItem = makeInventoryItem({
    product_id: 101,
    sku: 'SKU-101',
    available_quantity: 0,
    cost_price: 420,
  });
  const lowItem = makeInventoryItem({
    id: 2,
    product_id: 102,
    sku: 'SKU-102',
    product_name: 'Almond Pack 500g',
    available_quantity: 8,
    minimum_stock_level: 5,
    reorder_level: 12,
    cost_price: 300,
    stock_state: 'Low Stock',
  });
  const sugFor101 = makeSuggestion({ product_id: 101, sku: 'SKU-101' });
  const sugFor103 = makeSuggestion({
    product_id: 103,
    sku: 'SKU-103',
    product_name: 'Dry Fig Box',
    current_stock: 4,
    daily_velocity: 0,
    suggested_order_qty: 16,
    preferred_supplier_name: null,
    unit_cost: 250,
    severity: 'Low',
  });

  const ownerRows = buildLiveLowStockItems({
    outOfStockItems: [outItem],
    lowStockItems: [lowItem],
    suggestions: [sugFor101, sugFor103],
    canViewCost: true,
  });

  assert.equal(ownerRows.length, 3);
  assert.equal(ownerRows[0].sku, 'SKU-101');
  assert.equal(ownerRows[0].severity, 'Critical');
  assert.equal(ownerRows[0].daysRemaining, 0);
  assert.equal(ownerRows[0].unitCost, 410);
  assert.equal(ownerRows[0].supplier, 'Metro Wholesale');

  const item102 = ownerRows.find((r) => r.sku === 'SKU-102');
  assert.ok(item102);
  assert.equal(item102.daysRemaining, null);
  assert.equal(item102.severity, 'Low');

  const item103 = ownerRows.find((r) => r.sku === 'SKU-103');
  assert.ok(item103);
  assert.equal(item103.daysRemaining, null);
  assert.equal(item103.supplier, 'Unspecified supplier');

  const managerRows = buildLiveLowStockItems({
    outOfStockItems: [outItem],
    lowStockItems: [lowItem],
    suggestions: [sugFor101],
    canViewCost: false,
  });
  assert.ok(managerRows.every((r) => r.unitCost === null));
});

test('computeLiveBusinessInsights returns empty array when data is insufficient or profit is restricted', () => {
  const emptySummary = makeSummary();

  assert.deepEqual(
    computeLiveBusinessInsights({
      summary: emptySummary,
      branchComparison: [],
      categories: [],
      lowStockItems: [],
      festivalAlerts: [],
      isSingleBranch: false,
      canViewProfit: true,
    }),
    []
  );

  assert.deepEqual(
    computeLiveBusinessInsights({
      summary: makeSummary({ net_sales: 50000, total_orders: 12 }),
      branchComparison: [],
      categories: [],
      lowStockItems: [
        {
          id: 'br-1-SKU-101',
          sku: 'SKU-101',
          productName: 'Rice',
          category: 'Groceries',
          branchId: 'br-1',
          branchName: 'Mumbai',
          currentStock: 0,
          reorderPoint: 10,
          recommendedOrderQty: 20,
          daysRemaining: null,
          unitCost: null,
          supplier: 'Metro Wholesale',
          severity: 'Critical',
        },
      ],
      festivalAlerts: [],
      isSingleBranch: true,
      canViewProfit: false,
    }),
    []
  );
});

test('computeLiveBusinessInsights derives live branch, margin, inventory, and festival insights for Owner', () => {
  const summary = makeSummary({
    net_sales: 125000,
    total_revenue: 130000,
    total_tax: 5000,
    total_orders: 45,
    total_units_sold: 140,
    average_bill_value: 2777.78,
    gross_profit: 35000,
    gross_margin_pct: 28,
  });

  const branches: BranchComparisonItem[] = [
    {
      branch_id: 'br-1',
      code: 'MUM-01',
      name: 'Mumbai Central',
      city: 'Mumbai',
      status: 'Optimal',
      net_sales: 85000,
      target_sales: 80000,
      attainment_pct: 106.25,
      gross_profit: 24000,
      gross_margin_pct: 28.2,
      orders_count: 30,
      average_bill_value: 2833,
      low_stock_count: 1,
    },
    {
      branch_id: 'br-2',
      code: 'BLR-01',
      name: 'Bengaluru Hub',
      city: 'Bengaluru',
      status: 'Attention',
      net_sales: 40000,
      target_sales: 60000,
      attainment_pct: 66.6,
      gross_profit: 11000,
      gross_margin_pct: 27.5,
      orders_count: 15,
      average_bill_value: 2666,
      low_stock_count: 2,
    },
  ];

  const categories: CategorySalesItem[] = [
    {
      category: 'Sweets',
      net_sales: 75000,
      units_sold: 90,
      share_pct: 60,
      bills_count: 28,
      gross_profit: 22500,
      gross_margin_pct: 30,
      profit_is_estimated: false,
    },
  ];

  const festivalAlerts: FestivalDemandAlert[] = [
    {
      id: 'fest-1',
      festivalName: 'Diwali Festive Week',
      festivalDate: '2026-12-18',
      dateWindow: '2026-12-15 – 2026-12-20',
      daysUntil: 16,
      projectedLiftPct: 35,
      affectedCategories: ['Sweets', 'Dry Fruits'],
      affectedProducts: ['Kaju Katli'],
      impactedBranchIds: ['br-1'],
      estimatedDemandUnits: 200,
      availableStockUnits: 120,
      suggestedOrderQty: 80,
      estimatedAdditionalRevenue: 25000,
      readinessStatus: 'Action Required',
      actionSummary: 'Diwali in 16 days',
    },
  ];

  const insights = computeLiveBusinessInsights({
    summary,
    branchComparison: branches,
    categories,
    lowStockItems: [
      {
        id: 'br-1-SKU-101',
        sku: 'SKU-101',
        productName: 'Basmati Rice 5kg',
        category: 'Groceries',
        branchId: 'br-1',
        branchName: 'Mumbai Central',
        currentStock: 0,
        reorderPoint: 10,
        recommendedOrderQty: 30,
        daysRemaining: 0,
        unitCost: 410,
        supplier: 'Metro Wholesale',
        severity: 'Critical',
      },
    ],
    festivalAlerts,
    isSingleBranch: false,
    canViewProfit: true,
  });

  assert.equal(insights.length, 4);
  assert.ok(insights[0].title.includes('Mumbai Central'));
  assert.ok(insights[1].title.includes('Sweets'));
  assert.ok(insights[2].title.includes('1 critical SKU'));
  assert.ok(insights[3].title.includes('Diwali Festive Week'));
});
