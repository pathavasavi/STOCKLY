import type {
  Branch,
  BusinessInsight,
  DateRangeKey,
  EmployeeRecord,
  FestivalDemandAlert,
  KpiSummary,
  LowStockItem,
  ProductPerformance,
  PurchaseOrderRecord,
  SalesTrendPoint,
  StockTransferSuggestion,
} from '../types/retail';

export const DATE_RANGE_OPTIONS: {
  key: DateRangeKey;
  shortLabel: string;
  label: string;
  periodDays: number;
}[] = [
  { key: '7d', shortLabel: '7D', label: 'Last 7 Days', periodDays: 7 },
  { key: '30d', shortLabel: '30D', label: 'Last 30 Days', periodDays: 30 },
  { key: '90d', shortLabel: '90D', label: 'Last 90 Days', periodDays: 90 },
  { key: 'ytd', shortLabel: 'YTD', label: 'Year to Date', periodDays: 330 },
];

export const BRANCHES: Branch[] = [
  {
    id: 'br-mum',
    code: 'MUM-01',
    name: 'Mumbai Flagship',
    city: 'Lower Parel, Mumbai',
    region: 'West',
    manager: 'Rohan Deshmukh',
    sqft: 18500,
    staffCount: 44,
    status: 'Peak Load',
    inventoryValue: 8640000,
    skuCount: 1420,
    monthlyTarget: 4600000,
    salesShare: 0.28,
    grossMarginPct: 31.4,
    growthPct: 14.2,
    avgOrderValue: 4920,
  },
  {
    id: 'br-blr',
    code: 'BLR-02',
    name: 'Bengaluru Central',
    city: 'Indiranagar, Bengaluru',
    region: 'South',
    manager: 'Ananya Nair',
    sqft: 15200,
    staffCount: 38,
    status: 'Optimal',
    inventoryValue: 7420000,
    skuCount: 1310,
    monthlyTarget: 4100000,
    salesShare: 0.24,
    grossMarginPct: 29.8,
    growthPct: 11.8,
    avgOrderValue: 4680,
  },
  {
    id: 'br-del',
    code: 'DEL-03',
    name: 'Delhi NCR Hub',
    city: 'Connaught Place, New Delhi',
    region: 'North',
    manager: 'Vikramaditya Mehta',
    sqft: 16800,
    staffCount: 41,
    status: 'Attention',
    inventoryValue: 6950000,
    skuCount: 1280,
    monthlyTarget: 3900000,
    salesShare: 0.21,
    grossMarginPct: 27.6,
    growthPct: 6.4,
    avgOrderValue: 4410,
  },
  {
    id: 'br-hyd',
    code: 'HYD-04',
    name: 'Hyderabad Jubilee',
    city: 'Banjara Hills, Hyderabad',
    region: 'South',
    manager: 'Karthik Reddy',
    sqft: 12400,
    staffCount: 29,
    status: 'Optimal',
    inventoryValue: 4880000,
    skuCount: 1090,
    monthlyTarget: 2800000,
    salesShare: 0.15,
    grossMarginPct: 29.1,
    growthPct: 16.5,
    avgOrderValue: 4540,
  },
  {
    id: 'br-pun',
    code: 'PUN-05',
    name: 'Pune Westend',
    city: 'Koregaon Park, Pune',
    region: 'West',
    manager: 'Sneha Kulkarni',
    sqft: 10600,
    staffCount: 24,
    status: 'Optimal',
    inventoryValue: 3910000,
    skuCount: 980,
    monthlyTarget: 2200000,
    salesShare: 0.12,
    grossMarginPct: 28.4,
    growthPct: 9.2,
    avgOrderValue: 4190,
  },
];

const BASE_MONTHLY_TOTAL_SALES = 16_850_000;

export const DATE_MULTIPLIERS: Record<DateRangeKey, number> = {
  '7d': 0.245,
  '30d': 1.0,
  '90d': 2.86,
  ytd: 10.42,
};

const TREND_SERIES_LABELS: Record<DateRangeKey, string[]> = {
  '7d': ['Nov 21', 'Nov 22', 'Nov 23', 'Nov 24', 'Nov 25', 'Nov 26', 'Nov 27'],
  '30d': [
    'Oct 29',
    'Nov 01',
    'Nov 04',
    'Nov 07',
    'Nov 10',
    'Nov 13',
    'Nov 16',
    'Nov 19',
    'Nov 22',
    'Nov 25',
    'Nov 27',
  ],
  '90d': [
    'Wk 1',
    'Wk 2',
    'Wk 3',
    'Wk 4',
    'Wk 5',
    'Wk 6',
    'Wk 7',
    'Wk 8',
    'Wk 9',
    'Wk 10',
    'Wk 11',
    'Wk 12',
  ],
  ytd: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov'],
};

const TREND_SHAPES: Record<DateRangeKey, number[]> = {
  '7d': [0.88, 1.06, 1.18, 0.91, 0.95, 1.04, 1.12],
  '30d': [0.86, 0.92, 0.98, 0.94, 1.04, 1.01, 1.09, 1.05, 1.14, 1.11, 1.18],
  '90d': [0.84, 0.87, 0.91, 0.89, 0.96, 1.02, 0.99, 1.08, 1.15, 1.12, 1.18, 1.22],
  ytd: [0.78, 0.76, 0.85, 0.88, 0.93, 0.91, 0.95, 1.02, 1.08, 1.24, 1.28],
};

export const TOP_PRODUCTS: ProductPerformance[] = [
  {
    id: 'prd-01',
    sku: 'ELC-4821',
    name: 'AeroSound ANC Wireless Headphones',
    category: 'Electronics',
    unitPrice: 8499,
    unitsSold: 312,
    availableStock: 184,
    reorderPoint: 90,
    revenue: 2651688,
    marginPct: 32.5,
    stockStatus: 'In Stock',
    primaryBranchId: 'br-blr',
    trendPct: 18.4,
  },
  {
    id: 'prd-02',
    sku: 'APP-1094',
    name: 'Merino Blend Structured Overcoat',
    category: 'Apparel',
    unitPrice: 6999,
    unitsSold: 284,
    availableStock: 34,
    reorderPoint: 110,
    revenue: 1987716,
    marginPct: 44.0,
    stockStatus: 'Low Stock',
    primaryBranchId: 'br-del',
    trendPct: 24.2,
  },
  {
    id: 'prd-03',
    sku: 'FTW-2210',
    name: 'Strider Pro Knit Running Shoes',
    category: 'Footwear',
    unitPrice: 5499,
    unitsSold: 346,
    availableStock: 215,
    reorderPoint: 100,
    revenue: 1902654,
    marginPct: 38.2,
    stockStatus: 'In Stock',
    primaryBranchId: 'br-mum',
    trendPct: 11.6,
  },
  {
    id: 'prd-04',
    sku: 'HOM-7730',
    name: 'Nordic Ceramic Espresso Set (6-Pc)',
    category: 'Home & Living',
    unitPrice: 3299,
    unitsSold: 428,
    availableStock: 260,
    reorderPoint: 120,
    revenue: 1411972,
    marginPct: 41.8,
    stockStatus: 'In Stock',
    primaryBranchId: 'br-mum',
    trendPct: 14.9,
  },
  {
    id: 'prd-05',
    sku: 'ELC-5102',
    name: 'PulseFit AMOLED Smartwatch Series 4',
    category: 'Electronics',
    unitPrice: 11999,
    unitsSold: 114,
    availableStock: 29,
    reorderPoint: 85,
    revenue: 1367886,
    marginPct: 26.4,
    stockStatus: 'Low Stock',
    primaryBranchId: 'br-hyd',
    trendPct: 9.8,
  },
  {
    id: 'prd-06',
    sku: 'ACC-3391',
    name: 'Full-Grain Leather Commuter Tote',
    category: 'Accessories',
    unitPrice: 4899,
    unitsSold: 245,
    availableStock: 142,
    reorderPoint: 75,
    revenue: 1200255,
    marginPct: 46.5,
    stockStatus: 'In Stock',
    primaryBranchId: 'br-pun',
    trendPct: 7.3,
  },
  {
    id: 'prd-07',
    sku: 'APP-1482',
    name: 'Selvedge Slim Tapered Denim',
    category: 'Apparel',
    unitPrice: 3799,
    unitsSold: 298,
    availableStock: 190,
    reorderPoint: 95,
    revenue: 1132102,
    marginPct: 42.1,
    stockStatus: 'In Stock',
    primaryBranchId: 'br-blr',
    trendPct: -2.1,
  },
];

export const LOW_STOCK_ITEMS: LowStockItem[] = [
  {
    id: 'ls-01',
    sku: 'APP-1094',
    productName: 'Merino Blend Structured Overcoat',
    category: 'Apparel',
    branchId: 'br-del',
    branchName: 'Delhi NCR Hub',
    currentStock: 8,
    reorderPoint: 45,
    recommendedOrderQty: 80,
    daysRemaining: 2,
    unitCost: 3920,
    supplier: 'Raymond Apparel Supply',
    severity: 'Critical',
  },
  {
    id: 'ls-02',
    sku: 'ELC-5102',
    productName: 'PulseFit AMOLED Smartwatch Series 4',
    category: 'Electronics',
    branchId: 'br-mum',
    branchName: 'Mumbai Flagship',
    currentStock: 11,
    reorderPoint: 40,
    recommendedOrderQty: 65,
    daysRemaining: 3,
    unitCost: 8830,
    supplier: 'NexTech Distribution',
    severity: 'Critical',
  },
  {
    id: 'ls-03',
    sku: 'HOM-8812',
    productName: 'Artisan Scented Soy Candle Trio',
    category: 'Home & Living',
    branchId: 'br-blr',
    branchName: 'Bengaluru Central',
    currentStock: 14,
    reorderPoint: 60,
    recommendedOrderQty: 120,
    daysRemaining: 3,
    unitCost: 780,
    supplier: 'Verve Homeware Co.',
    severity: 'Critical',
  },
  {
    id: 'ls-04',
    sku: 'APP-1520',
    productName: 'Quilted Thermal Puffer Jacket',
    category: 'Apparel',
    branchId: 'br-mum',
    branchName: 'Mumbai Flagship',
    currentStock: 9,
    reorderPoint: 38,
    recommendedOrderQty: 70,
    daysRemaining: 2,
    unitCost: 3100,
    supplier: 'Alpine Knitwear Ltd.',
    severity: 'Critical',
  },
  {
    id: 'ls-05',
    sku: 'FTW-2295',
    productName: 'Chelsea Suede Weatherproof Boots',
    category: 'Footwear',
    branchId: 'br-del',
    branchName: 'Delhi NCR Hub',
    currentStock: 19,
    reorderPoint: 50,
    recommendedOrderQty: 60,
    daysRemaining: 5,
    unitCost: 3450,
    supplier: 'Solitaire Footwear Ind.',
    severity: 'Low',
  },
  {
    id: 'ls-06',
    sku: 'ELC-4890',
    productName: 'MagCharge 3-in-1 Travel Dock',
    category: 'Electronics',
    branchId: 'br-hyd',
    branchName: 'Hyderabad Jubilee',
    currentStock: 16,
    reorderPoint: 45,
    recommendedOrderQty: 75,
    daysRemaining: 4,
    unitCost: 2100,
    supplier: 'NexTech Distribution',
    severity: 'Low',
  },
  {
    id: 'ls-07',
    sku: 'ACC-3410',
    productName: 'Cashmere Blend Winter Scarf',
    category: 'Accessories',
    branchId: 'br-pun',
    branchName: 'Pune Westend',
    currentStock: 22,
    reorderPoint: 55,
    recommendedOrderQty: 90,
    daysRemaining: 6,
    unitCost: 1150,
    supplier: 'Alpine Knitwear Ltd.',
    severity: 'Low',
  },
];

export const STOCK_TRANSFER_SUGGESTIONS: StockTransferSuggestion[] = [
  {
    id: 'tr-01',
    sku: 'APP-1094',
    productName: 'Merino Blend Structured Overcoat',
    fromBranchId: 'br-pun',
    fromBranchName: 'Pune Westend',
    fromBranchSurplus: 42,
    toBranchId: 'br-del',
    toBranchName: 'Delhi NCR Hub',
    toBranchDeficit: 37,
    transferQty: 28,
    estimatedTransitDays: 2,
    impactNote: 'Covers 7-day winter demand gap in Delhi NCR without immediate vendor rush fee',
    priority: 'High',
  },
  {
    id: 'tr-02',
    sku: 'ELC-5102',
    productName: 'PulseFit AMOLED Smartwatch Series 4',
    fromBranchId: 'br-hyd',
    fromBranchName: 'Hyderabad Jubilee',
    fromBranchSurplus: 31,
    toBranchId: 'br-mum',
    toBranchName: 'Mumbai Flagship',
    toBranchDeficit: 29,
    transferQty: 20,
    estimatedTransitDays: 1,
    impactNote: 'Prevents Mumbai weekend stockout ahead of Dec gifting surge',
    priority: 'High',
  },
  {
    id: 'tr-03',
    sku: 'FTW-2295',
    productName: 'Chelsea Suede Weatherproof Boots',
    fromBranchId: 'br-blr',
    fromBranchName: 'Bengaluru Central',
    fromBranchSurplus: 36,
    toBranchId: 'br-del',
    toBranchName: 'Delhi NCR Hub',
    toBranchDeficit: 31,
    transferQty: 24,
    estimatedTransitDays: 2,
    impactNote: 'Rebalances slow southern winter sizes (UK 8–10) to northern peak demand',
    priority: 'Medium',
  },
];

export const INITIAL_PURCHASE_ORDERS: PurchaseOrderRecord[] = [
  {
    id: 'po-101',
    poNumber: 'PO-2026-4418',
    sku: 'ELC-4821',
    productName: 'AeroSound ANC Wireless Headphones',
    branchId: 'br-blr',
    branchName: 'Bengaluru Central',
    supplier: 'NexTech Distribution',
    quantity: 120,
    totalCost: 684000,
    status: 'In Transit',
    etaDate: 'Nov 30, 2026',
    source: 'Festival Buffer',
  },
  {
    id: 'po-102',
    poNumber: 'PO-2026-4419',
    sku: 'HOM-7730',
    productName: 'Nordic Ceramic Espresso Set (6-Pc)',
    branchId: 'br-mum',
    branchName: 'Mumbai Flagship',
    supplier: 'Verve Homeware Co.',
    quantity: 180,
    totalCost: 345600,
    status: 'Submitted',
    etaDate: 'Dec 02, 2026',
    source: 'Manual',
  },
  {
    id: 'po-103',
    poNumber: 'PO-2026-4412',
    sku: 'FTW-2210',
    productName: 'Strider Pro Knit Running Shoes',
    branchId: 'br-hyd',
    branchName: 'Hyderabad Jubilee',
    supplier: 'Solitaire Footwear Ind.',
    quantity: 95,
    totalCost: 323000,
    status: 'Received',
    etaDate: 'Nov 25, 2026',
    source: 'Low Stock',
  },
];

export const FESTIVAL_ALERTS: FestivalDemandAlert[] = [
  {
    id: 'fest-01',
    festivalName: 'Christmas & Year-End Holiday Surge',
    festivalDate: 'Dec 25, 2026',
    dateWindow: 'Dec 18 – Dec 31',
    daysUntil: 21,
    projectedLiftPct: 38,
    affectedCategories: ['Apparel', 'Electronics', 'Home & Living'],
    affectedProducts: [
      'Merino Blend Structured Overcoat',
      'AeroSound ANC Wireless Headphones',
      'Artisan Scented Soy Candle Trio',
    ],
    impactedBranchIds: ['br-mum', 'br-blr', 'br-del', 'br-hyd', 'br-pun'],
    estimatedDemandUnits: 1920,
    availableStockUnits: 1140,
    suggestedOrderQty: 780,
    estimatedAdditionalRevenue: 6420000,
    readinessStatus: 'Action Required',
    actionSummary: 'Order 780 buffer units across winter outerwear and audio gifting SKUs before Dec 10.',
  },
  {
    id: 'fest-02',
    festivalName: 'New Year Clearance & Winter Peak',
    festivalDate: 'Jan 01, 2027',
    dateWindow: 'Jan 01 – Jan 10',
    daysUntil: 35,
    projectedLiftPct: 24,
    affectedCategories: ['Footwear', 'Apparel', 'Accessories'],
    affectedProducts: [
      'Chelsea Suede Weatherproof Boots',
      'Quilted Thermal Puffer Jacket',
      'Cashmere Blend Winter Scarf',
    ],
    impactedBranchIds: ['br-mum', 'br-del', 'br-pun'],
    estimatedDemandUnits: 1240,
    availableStockUnits: 860,
    suggestedOrderQty: 380,
    estimatedAdditionalRevenue: 3180000,
    readinessStatus: 'Buffer Partial',
    actionSummary: 'Rebalance UK 8–10 footwear inventory from Pune to Delhi NCR and procure 380 scarves.',
  },
  {
    id: 'fest-03',
    festivalName: 'Makar Sankranti & Pongal Harvest Sale',
    festivalDate: 'Jan 14, 2027',
    dateWindow: 'Jan 13 – Jan 17',
    daysUntil: 48,
    projectedLiftPct: 31,
    affectedCategories: ['Home & Living', 'Apparel'],
    affectedProducts: [
      'Nordic Ceramic Espresso Set (6-Pc)',
      'Selvedge Slim Tapered Denim',
    ],
    impactedBranchIds: ['br-blr', 'br-hyd'],
    estimatedDemandUnits: 890,
    availableStockUnits: 840,
    suggestedOrderQty: 50,
    estimatedAdditionalRevenue: 2450000,
    readinessStatus: 'Stocked',
    actionSummary: 'South zone fulfillment at 94% readiness; add minor buffer for ceramic dining sets.',
  },
  {
    id: 'fest-04',
    festivalName: 'Republic Day Retail Mega Event',
    festivalDate: 'Jan 26, 2027',
    dateWindow: 'Jan 22 – Jan 27',
    daysUntil: 60,
    projectedLiftPct: 42,
    affectedCategories: ['Electronics', 'Footwear', 'Accessories'],
    affectedProducts: [
      'PulseFit AMOLED Smartwatch Series 4',
      'Strider Pro Knit Running Shoes',
      'MagCharge 3-in-1 Travel Dock',
    ],
    impactedBranchIds: ['br-mum', 'br-blr', 'br-del', 'br-hyd', 'br-pun'],
    estimatedDemandUnits: 2350,
    availableStockUnits: 1210,
    suggestedOrderQty: 1140,
    estimatedAdditionalRevenue: 7150000,
    readinessStatus: 'Action Required',
    actionSummary: 'Lock vendor lead times for smartwatch and audio SKUs by Dec 28 to prevent Q1 stockouts.',
  },
];

export const EMPLOYEES: EmployeeRecord[] = [
  {
    id: 'emp-01',
    empCode: 'EMP-104',
    name: 'Rohan Deshmukh',
    role: 'Regional Store Director',
    department: 'Store Operations',
    branchId: 'br-mum',
    branchName: 'Mumbai Flagship',
    shift: 'General',
    status: 'Active',
    email: 'rohan.d@vantageretail.in',
  },
  {
    id: 'emp-02',
    empCode: 'EMP-118',
    name: 'Ananya Nair',
    role: 'Branch Operations Manager',
    department: 'Store Operations',
    branchId: 'br-blr',
    branchName: 'Bengaluru Central',
    shift: 'General',
    status: 'Active',
    email: 'ananya.n@vantageretail.in',
  },
  {
    id: 'emp-03',
    empCode: 'EMP-127',
    name: 'Vikramaditya Mehta',
    role: 'Branch Manager',
    department: 'Store Operations',
    branchId: 'br-del',
    branchName: 'Delhi NCR Hub',
    shift: 'General',
    status: 'Active',
    email: 'vikram.m@vantageretail.in',
  },
  {
    id: 'emp-04',
    empCode: 'EMP-139',
    name: 'Karthik Reddy',
    role: 'Branch Manager',
    department: 'Store Operations',
    branchId: 'br-hyd',
    branchName: 'Hyderabad Jubilee',
    shift: 'General',
    status: 'Active',
    email: 'karthik.r@vantageretail.in',
  },
  {
    id: 'emp-05',
    empCode: 'EMP-142',
    name: 'Sneha Kulkarni',
    role: 'Branch Manager',
    department: 'Store Operations',
    branchId: 'br-pun',
    branchName: 'Pune Westend',
    shift: 'General',
    status: 'Active',
    email: 'sneha.k@vantageretail.in',
  },
  {
    id: 'emp-06',
    empCode: 'EMP-205',
    name: 'Siddharth Joshi',
    role: 'Lead Inventory Planner',
    department: 'Inventory',
    branchId: 'br-mum',
    branchName: 'Mumbai Flagship',
    shift: 'Morning',
    status: 'Active',
    email: 'siddharth.j@vantageretail.in',
  },
  {
    id: 'emp-07',
    empCode: 'EMP-214',
    name: 'Meera Krishnan',
    role: 'Senior Merchandiser',
    department: 'Merchandising',
    branchId: 'br-blr',
    branchName: 'Bengaluru Central',
    shift: 'General',
    status: 'Active',
    email: 'meera.k@vantageretail.in',
  },
  {
    id: 'emp-08',
    empCode: 'EMP-231',
    name: 'Arjun Kapoor',
    role: 'Floor Sales Supervisor',
    department: 'Sales',
    branchId: 'br-del',
    branchName: 'Delhi NCR Hub',
    shift: 'Evening',
    status: 'On Leave',
    email: 'arjun.k@vantageretail.in',
  },
];

export function getFilteredKpis(branchId: string, dateRange: DateRangeKey): KpiSummary {
  const dateFactor = DATE_MULTIPLIERS[dateRange];
  const selectedBranch = BRANCHES.find((b) => b.id === branchId);

  const share = selectedBranch ? selectedBranch.salesShare : 1;
  const totalSales = Math.round(BASE_MONTHLY_TOTAL_SALES * dateFactor * share);

  const salesDeltaPct = selectedBranch
    ? selectedBranch.growthPct
    : Number(BRANCHES.reduce((acc, b) => acc + b.growthPct * b.salesShare, 0).toFixed(1));

  const previousSales = Math.round(totalSales / (1 + salesDeltaPct / 100));

  const weightedMargin = selectedBranch
    ? selectedBranch.grossMarginPct
    : BRANCHES.reduce((acc, b) => acc + b.grossMarginPct * b.salesShare, 0);

  const grossProfit = Math.round(totalSales * (weightedMargin / 100));
  const profitDeltaPct = Number((salesDeltaPct + 1.4).toFixed(1));

  const avgOrderValue = selectedBranch
    ? selectedBranch.avgOrderValue
    : Math.round(BRANCHES.reduce((acc, b) => acc + b.avgOrderValue * b.salesShare, 0));
  const totalOrders = Math.round(totalSales / avgOrderValue);
  const ordersDeltaPct = Number((salesDeltaPct - 1.1).toFixed(1));

  const inventoryValue = selectedBranch
    ? selectedBranch.inventoryValue
    : BRANCHES.reduce((acc, b) => acc + b.inventoryValue, 0);

  const activeSkus = selectedBranch
    ? selectedBranch.skuCount
    : BRANCHES.reduce((acc, b) => acc + b.skuCount, 0);

  const filteredLowStock =
    branchId === 'all'
      ? LOW_STOCK_ITEMS
      : LOW_STOCK_ITEMS.filter((item) => item.branchId === branchId);

  const criticalStockCount = filteredLowStock.filter((i) => i.severity === 'Critical').length;

  const filteredAlerts =
    branchId === 'all'
      ? FESTIVAL_ALERTS
      : FESTIVAL_ALERTS.filter((a) => a.impactedBranchIds.includes(branchId));
  const actionableAlertsCount = filteredAlerts.filter(
    (a) => a.readinessStatus === 'Action Required'
  ).length;

  const annualizedSales = BASE_MONTHLY_TOTAL_SALES * 12 * share;
  const inventoryTurnover = Number(((annualizedSales * 0.7) / inventoryValue).toFixed(1));

  return {
    totalSales,
    previousSales,
    salesDeltaPct,
    grossProfit,
    grossMarginPct: Number(weightedMargin.toFixed(1)),
    profitDeltaPct,
    totalOrders,
    ordersDeltaPct,
    avgOrderValue,
    inventoryValue,
    inventoryTurnover,
    activeSkus,
    lowStockCount: filteredLowStock.length,
    criticalStockCount,
    actionableAlertsCount,
  };
}

export function getSalesTrendData(branchId: string, dateRange: DateRangeKey): SalesTrendPoint[] {
  const labels = TREND_SERIES_LABELS[dateRange];
  const shape = TREND_SHAPES[dateRange];
  const selectedBranch = BRANCHES.find((b) => b.id === branchId);
  const share = selectedBranch ? selectedBranch.salesShare : 1;
  const marginRate = (selectedBranch ? selectedBranch.grossMarginPct : 29.6) / 100;
  const aov = selectedBranch ? selectedBranch.avgOrderValue : 4640;

  const totalPeriodSales = BASE_MONTHLY_TOTAL_SALES * DATE_MULTIPLIERS[dateRange] * share;
  const avgPointSales = totalPeriodSales / labels.length;

  return labels.map((label, idx) => {
    const multiplier = shape[idx] ?? 1;
    const branchWave = selectedBranch
      ? 1 + Math.sin(idx + selectedBranch.code.charCodeAt(0)) * 0.05
      : 1;
    const sales = Math.round(avgPointSales * multiplier * branchWave);
    const target = Math.round(avgPointSales * (0.95 + idx * 0.012));
    const previousSales = Math.round(sales / 1.11);
    const grossProfit = Math.round(sales * marginRate);
    const orders = Math.max(12, Math.round(sales / aov));

    return {
      label,
      sales,
      target,
      previousSales,
      grossProfit,
      orders,
    };
  });
}

export function getBranchChartData(dateRange: DateRangeKey) {
  const dateFactor = DATE_MULTIPLIERS[dateRange];
  return BRANCHES.map((branch) => {
    const actualSales = Math.round(BASE_MONTHLY_TOTAL_SALES * dateFactor * branch.salesShare);
    const targetSales = Math.round(branch.monthlyTarget * dateFactor);
    const grossProfit = Math.round(actualSales * (branch.grossMarginPct / 100));
    const orders = Math.round(actualSales / branch.avgOrderValue);
    return {
      id: branch.id,
      code: branch.code,
      name: branch.name
        .replace(' Flagship', '')
        .replace(' Central', '')
        .replace(' Hub', '')
        .replace(' Jubilee', '')
        .replace(' Westend', ''),
      fullName: branch.name,
      city: branch.city,
      status: branch.status,
      actualSales,
      targetSales,
      grossProfit,
      grossMarginPct: branch.grossMarginPct,
      growthPct: branch.growthPct,
      orders,
      attainmentPct: Math.round((actualSales / targetSales) * 100),
    };
  });
}

export function getFilteredTopProducts(
  branchId: string,
  dateRange: DateRangeKey
): ProductPerformance[] {
  const dateFactor = DATE_MULTIPLIERS[dateRange];
  const selectedBranch = BRANCHES.find((b) => b.id === branchId);
  const branchFactor = selectedBranch ? selectedBranch.salesShare : 1;

  return TOP_PRODUCTS.map((product) => {
    const affinityBoost =
      selectedBranch && product.primaryBranchId === selectedBranch.id ? 1.35 : 0.92;
    const scale = dateFactor * branchFactor * (selectedBranch ? affinityBoost : 1);
    const unitsSold = Math.max(4, Math.round(product.unitsSold * scale));
    const revenue = unitsSold * product.unitPrice;
    const availableStock = selectedBranch
      ? Math.max(4, Math.round(product.availableStock * selectedBranch.salesShare))
      : product.availableStock;
    return {
      ...product,
      unitsSold,
      revenue,
      availableStock,
    };
  }).sort((a, b) => b.revenue - a.revenue);
}

export function getCategoryBreakdown(branchId: string, dateRange: DateRangeKey) {
  const products = getFilteredTopProducts(branchId, dateRange);
  const map = new Map<string, { category: string; revenue: number; units: number; marginSum: number; count: number }>();

  for (const p of products) {
    const existing = map.get(p.category) ?? {
      category: p.category,
      revenue: 0,
      units: 0,
      marginSum: 0,
      count: 0,
    };
    existing.revenue += p.revenue;
    existing.units += p.unitsSold;
    existing.marginSum += p.marginPct;
    existing.count += 1;
    map.set(p.category, existing);
  }

  return Array.from(map.values())
    .map((entry) => ({
      category: entry.category,
      revenue: entry.revenue,
      units: entry.units,
      avgMarginPct: Number((entry.marginSum / entry.count).toFixed(1)),
    }))
    .sort((a, b) => b.revenue - a.revenue);
}

export function getBusinessInsights(
  branchId: string,
  dateRange: DateRangeKey
): BusinessInsight[] {
  const branchData = getBranchChartData(dateRange);
  const selectedBranch = BRANCHES.find((b) => b.id === branchId);
  const topBranch = [...branchData].sort((a, b) => b.attainmentPct - a.attainmentPct)[0];
  const laggingBranch = [...branchData].sort((a, b) => a.attainmentPct - b.attainmentPct)[0];

  const lowStockFiltered =
    branchId === 'all'
      ? LOW_STOCK_ITEMS
      : LOW_STOCK_ITEMS.filter((item) => item.branchId === branchId);
  const criticalCount = lowStockFiltered.filter((i) => i.severity === 'Critical').length;

  const nearestAlert = FESTIVAL_ALERTS[0];

  return [
    {
      id: 'ins-1',
      category: 'Branch',
      title: selectedBranch
        ? `${selectedBranch.name} tracking at ${
            branchData.find((b) => b.id === selectedBranch.id)?.attainmentPct ?? 100
          }% of quota`
        : `${topBranch.fullName} leads target attainment`,
      detail: selectedBranch
        ? `Gross margin stands at ${selectedBranch.grossMarginPct}% with ₹${selectedBranch.avgOrderValue.toLocaleString('en-IN')} avg ticket size.`
        : `${topBranch.code} hit ${topBranch.attainmentPct}% of period quota, while ${laggingBranch.code} trails at ${laggingBranch.attainmentPct}%.`,
      metricBadge: selectedBranch
        ? `+${selectedBranch.growthPct}% YoY`
        : `${topBranch.attainmentPct}% quota`,
      tone: 'positive',
      targetSection: 'branch-performance',
    },
    {
      id: 'ins-2',
      category: 'Inventory',
      title:
        criticalCount > 0
          ? `${criticalCount} critical SKUs face stockout within 72h`
          : 'No immediate 72-hour stockout risk',
      detail:
        criticalCount > 0
          ? `Apparel winter coats and wearable electronics need rush replenishment or inter-branch transfers.`
          : `Current safety buffers cover near-term velocity for this scope.`,
      metricBadge: `${lowStockFiltered.length} flagged`,
      tone: criticalCount > 0 ? 'warning' : 'neutral',
      targetSection: 'stock-transfers',
    },
    {
      id: 'ins-3',
      category: 'Margin',
      title: 'Apparel & Homeware driving margin expansion',
      detail:
        'Outerwear (44.0% GM) and Home & Living (41.8% GM) offset lower-margin consumer electronics.',
      metricBadge: '+1.4% margin lift',
      tone: 'positive',
      targetSection: 'sales-analytics',
    },
    {
      id: 'ins-4',
      category: 'Forecast',
      title: `${nearestAlert.festivalName} in ${nearestAlert.daysUntil} days`,
      detail: `Model projects +${nearestAlert.projectedLiftPct}% demand lift. Suggest ordering ${nearestAlert.suggestedOrderQty} buffer units.`,
      metricBadge: `+${nearestAlert.projectedLiftPct}% surge`,
      tone: 'warning',
      targetSection: 'festival-alerts',
    },
  ];
}
