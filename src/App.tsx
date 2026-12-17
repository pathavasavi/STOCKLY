import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, RefreshCw } from 'lucide-react';
import type {
  AnalyticsBill,
  BranchComparisonItem,
  CategorySalesItem,
  ProductSalesItem,
  SalesSummaryResponse,
  SalesTrendPointApi,
} from './types/analytics';
import type {
  Branch,
  DateRangeKey,
  FestivalDemandAlert,
  KpiSummary,
  LowStockItem,
  NavSection,
  ProductPerformance,
  PurchaseOrderRecord,
  SalesTrendPoint,
  StockTransferRecord,
} from './types/retail';
import { useAuth } from './context/AuthContext';
import type { ExpiryAlertsResponse } from './types/inventory';
import type { NotificationRecord } from './types/notifications';
import type {
  BranchIntelligenceSummaryItem,
  FestivalSummaryApi,
} from './types/forecasting';
import {
  ApiError,
  cancelPosBillApi,
  createPurchaseOrderV2Api,
  fetchAnalyticsBillsApi,
  fetchAnalyticsBranchesApi,
  fetchAnalyticsCategoriesApi,
  fetchAnalyticsProductsApi,
  fetchAnalyticsSummaryApi,
  fetchAnalyticsTrendApi,
  fetchBranchesApi,
  fetchBranchIntelligenceSummaryApi,
  fetchBranchInventoryApi,
  fetchExpiryAlertsApi,
  fetchFestivalAlertsApi,
  fetchNotificationsApi,
  fetchPurchaseOrdersApi,
  fetchPurchaseSuggestionsApi,
  fetchStockTransfersApi,
  markAllNotificationsReadApi,
  markNotificationReadApi,
  syncNotificationsApi,
} from './services/api';
import {
  buildLiveLowStockItems,
  computeLiveBusinessInsights,
} from './utils/overviewLiveData';
import { formatCurrencyExact, formatNumber, formatPercent } from './utils/formatters';
import { LoginPage } from './components/auth/LoginPage';
import { Sidebar } from './components/layout/Sidebar';
import { TopNav } from './components/layout/TopNav';
import { ExecutiveSummaryStrip } from './components/dashboard/ExecutiveSummaryStrip';
import { SalesTrendChart } from './components/dashboard/SalesTrendChart';
import { BranchPerformanceChart } from './components/dashboard/BranchPerformanceChart';
import { BranchRankingPanel } from './components/dashboard/BranchRankingPanel';
import { BusinessInsightsPanel } from './components/dashboard/BusinessInsightsPanel';
import { InventoryActionPanel } from './components/dashboard/InventoryActionPanel';
import { TopProductsTable } from './components/dashboard/TopProductsTable';
import { LowStockTable } from './components/dashboard/LowStockTable';
import { RecentBillsTable } from './components/dashboard/RecentBillsTable';
import { FestivalAlertsTable } from './components/dashboard/FestivalAlertsTable';
import { SalesAnalyticsView } from './components/views/SalesAnalyticsView';
import { BranchesView } from './components/views/BranchesView';
import { InventoryView } from './components/views/InventoryView';
import { PurchaseOrdersView } from './components/views/PurchaseOrdersView';
import { StockTransfersView } from './components/views/StockTransfersView';
import { DemandView } from './components/views/DemandView';
import { PosBillingView } from './components/views/PosBillingView';
import { SuppliersView } from './components/views/SuppliersView';
import { UsersView } from './components/views/UsersView';
import { VerificationOnboardingView } from './components/views/VerificationOnboardingView';
import { NotificationsView } from './components/views/NotificationsView';
import { BranchIntelligenceComparisonPanel } from './components/dashboard/BranchIntelligenceComparisonPanel';
import { ReportsView, SettingsView } from './components/views/OrganizationViews';

const DATE_RANGE_OPTIONS: {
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

const EMPTY_KPI_SUMMARY: KpiSummary = {
  totalSales: 0,
  previousSales: 0,
  salesDeltaPct: 0,
  grossProfit: 0,
  grossMarginPct: 0,
  profitDeltaPct: 0,
  totalOrders: 0,
  ordersDeltaPct: 0,
  avgOrderValue: 0,
  inventoryValue: 0,
  inventoryTurnover: null,
  activeSkus: 0,
  lowStockCount: 0,
  criticalStockCount: 0,
  actionableAlertsCount: 0,
};

function downloadCsv(filename: string, header: string[], rows: string[][]) {
  const csvContent = [header.join(','), ...rows.map((r) => r.join(','))].join('\n');
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

async function fetchAllInventoryByState(
  branchId: string,
  stockState: 'out_of_stock' | 'low_stock'
) {
  const firstPage = await fetchBranchInventoryApi({
    branch_id: branchId,
    stock_state: stockState,
    page: 1,
    page_size: 100,
  });
  if (firstPage.total_pages <= 1) {
    return firstPage.items;
  }
  const restPages = await Promise.all(
    Array.from({ length: firstPage.total_pages - 1 }, (_, idx) =>
      fetchBranchInventoryApi({
        branch_id: branchId,
        stock_state: stockState,
        page: idx + 2,
        page_size: 100,
      })
    )
  );
  return [
    ...firstPage.items,
    ...restPages.flatMap((res) => res.items),
  ];
}

export function App() {
  const { user, loading, login, logout } = useAuth();

  const [activeSection, setActiveSection] = useState<NavSection>('overview');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [selectedBranchId, setSelectedBranchId] = useState<string>('all');
  const [selectedDateRange, setSelectedDateRange] = useState<DateRangeKey>('30d');
  const [globalSearch, setGlobalSearch] = useState('');

  // Shared interactive operational state (100% backend-driven)
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrderRecord[]>([]);
  const [transferList, setTransferList] = useState<StockTransferRecord[]>([]);
  const [draftedLowStockKeys, setDraftedLowStockKeys] = useState<Record<string, boolean>>(
    {}
  );
  const [draftedAlertIds, setDraftedAlertIds] = useState<Record<string, boolean>>({});

  // Live Sales Analytics & Overview state from PostgreSQL
  const [liveSummary, setLiveSummary] = useState<SalesSummaryResponse | null>(null);
  const [liveTrend, setLiveTrend] = useState<SalesTrendPointApi[] | null>(null);
  const [liveBranchComparison, setLiveBranchComparison] = useState<
    BranchComparisonItem[] | null
  >(null);
  const [liveProductSales, setLiveProductSales] = useState<ProductSalesItem[] | null>(
    null
  );
  const [liveCategories, setLiveCategories] = useState<CategorySalesItem[] | null>(null);
  const [liveBills, setLiveBills] = useState<AnalyticsBill[]>([]);
  const [liveBillsTotal, setLiveBillsTotal] = useState(0);
  const [liveBillsPage, setLiveBillsPage] = useState(1);
  const [liveBillsTotalPages, setLiveBillsTotalPages] = useState(1);
  const [liveAnalyticsRefresh, setLiveAnalyticsRefresh] = useState(0);
  const [liveFestivalSummaries, setLiveFestivalSummaries] = useState<
    FestivalSummaryApi[] | null
  >(null);
  const [liveFestivalPaused, setLiveFestivalPaused] = useState(false);
  const [liveBranches, setLiveBranches] = useState<Branch[] | null>(null);
  const [liveLowStockItems, setLiveLowStockItems] = useState<LowStockItem[]>([]);
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);
  const [unreadNotificationCount, setUnreadNotificationCount] = useState(0);
  const [notificationsLoading, setNotificationsLoading] = useState(false);
  const [notificationsSyncing, setNotificationsSyncing] = useState(false);
  const [branchIntelligenceItems, setBranchIntelligenceItems] = useState<
    BranchIntelligenceSummaryItem[]
  >([]);
  const [overviewExpirySummary, setOverviewExpirySummary] = useState<ExpiryAlertsResponse | null>(
    null
  );

  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [lowStockLoading, setLowStockLoading] = useState(false);
  const [lowStockError, setLowStockError] = useState<string | null>(null);
  const [branchesError, setBranchesError] = useState<string | null>(null);
  const [operationsError, setOperationsError] = useState<string | null>(null);
  const [festivalError, setFestivalError] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<{
    type: 'error' | 'success';
    message: string;
  } | null>(null);

  const isPendingOwner = Boolean(
    user &&
      user.role === 'owner_admin' &&
      user.workspace_status &&
      user.workspace_status !== 'Approved'
  );
  const canViewProfit = Boolean(
    user?.permissions.includes('sales:view_company_profit')
  );
  const canViewInventoryCost = Boolean(
    user?.permissions.includes('inventory:view_cost')
  );

  // Sync role default section & branch scope whenever user signs in/out
  useEffect(() => {
    if (!user) {
      setActiveSection('overview');
      setSelectedBranchId('all');
      setGlobalSearch('');
      setLiveSummary(null);
      setLiveTrend(null);
      setLiveBranchComparison(null);
      setLiveProductSales(null);
      setLiveCategories(null);
      setLiveBills([]);
      setLiveBillsTotal(0);
      setLiveBillsPage(1);
      setLiveBillsTotalPages(1);
      setLiveFestivalSummaries(null);
      setLiveFestivalPaused(false);
      setLiveBranches(null);
      setLiveLowStockItems([]);
      setNotifications([]);
      setUnreadNotificationCount(0);
      setBranchIntelligenceItems([]);
      setOverviewExpirySummary(null);
      setPurchaseOrders([]);
      setTransferList([]);
      setDraftedLowStockKeys({});
      setDraftedAlertIds({});
      setOverviewError(null);
      setLowStockError(null);
      setBranchesError(null);
      setOperationsError(null);
      setFestivalError(null);
      setActionFeedback(null);
      return;
    }
    setSelectedBranchId(user.branch_id ?? 'all');
    if (user.role === 'cashier') {
      if (window.location.pathname !== '/pos') {
        window.history.replaceState(null, '', '/pos');
      }
      setActiveSection('pos-billing');
      return;
    }
    if (user.role === 'branch_manager') {
      if (window.location.pathname !== '/branch-dashboard') {
        window.history.replaceState(null, '', '/branch-dashboard');
      }
      setActiveSection(user.default_section);
      return;
    }
    if (
      user.role === 'owner_admin' &&
      user.workspace_status &&
      user.workspace_status !== 'Approved'
    ) {
      setActiveSection('verification-onboarding');
    } else {
      setActiveSection(user.default_section);
    }
  }, [user]);

  // Load workspace branches from backend when authenticated and workspace is active
  useEffect(() => {
    if (!user || isPendingOwner) return;
    let active = true;
    setBranchesError(null);
    fetchBranchesApi()
      .then((rows) => {
        if (!active) return;
        setLiveBranches(
          rows.map((b) => ({
            id: b.id,
            code: b.code,
            name: b.name,
            city: b.city,
            region: b.region,
            manager: b.manager_name,
            sqft: b.sqft,
            staffCount: b.staff_count,
            status: (b.status as Branch['status']) || 'Optimal',
            inventoryValue: b.inventory_value ?? 0,
            skuCount: b.sku_count,
            monthlyTarget: b.monthly_target,
            salesShare: b.sales_share,
            grossMarginPct: b.gross_margin_pct ?? 0,
            growthPct: b.growth_pct,
            avgOrderValue: b.avg_order_value,
            isActive: b.is_active,
            verificationStatus: b.verification_status,
          }))
        );
      })
      .catch((err) => {
        if (!active) return;
        setLiveBranches([]);
        setBranchesError(
          err instanceof ApiError ? err.message : 'Unable to load workspace branches.'
        );
      });
    return () => {
      active = false;
    };
  }, [user, isPendingOwner, liveAnalyticsRefresh]);

  // Load persisted POs & Stock Transfers from backend for permitted roles
  useEffect(() => {
    if (!user || isPendingOwner) return;
    let active = true;
    setOperationsError(null);
    const branchScope = user.branch_id ?? selectedBranchId;

    if (user.permissions.includes('purchase_orders:read')) {
      fetchPurchaseOrdersApi(branchScope)
        .then((rows) => {
          if (!active) return;
          setPurchaseOrders(rows);
        })
        .catch((err) => {
          if (!active) return;
          setPurchaseOrders([]);
          setOperationsError(
            err instanceof ApiError ? err.message : 'Unable to load purchase orders.'
          );
        });
    }
    if (user.permissions.includes('stock_transfers:read')) {
      fetchStockTransfersApi(branchScope)
        .then(({ items }) => {
          if (!active) return;
          setTransferList(items);
        })
        .catch((err) => {
          if (!active) return;
          setTransferList([]);
          setOperationsError(
            err instanceof ApiError ? err.message : 'Unable to load stock transfer suggestions.'
          );
        });
    }
    return () => {
      active = false;
    };
  }, [user, isPendingOwner, selectedBranchId, liveAnalyticsRefresh]);

  const effectiveBranchId = user?.branch_id ?? selectedBranchId;
  const canViewSalesAnalytics = Boolean(
    user &&
      !isPendingOwner &&
      (user.permissions.includes('sales:view_company_profit') ||
        user.permissions.includes('sales:view_branch'))
  );

  useEffect(() => {
    setLiveBillsPage(1);
  }, [effectiveBranchId, selectedDateRange]);

  // Load role-scoped persistent notifications
  useEffect(() => {
    if (!user || isPendingOwner || !user.permissions.includes('notifications:read')) {
      setNotifications([]);
      setUnreadNotificationCount(0);
      return;
    }
    let active = true;
    setNotificationsLoading(true);
    const branchScope = user.branch_id ?? (selectedBranchId !== 'all' ? selectedBranchId : undefined);
    fetchNotificationsApi({
      branch_id: branchScope,
      sync: user.role !== 'cashier',
      limit: 60,
    })
      .then((res) => {
        if (!active) return;
        setNotifications(res.items);
        setUnreadNotificationCount(res.unread_count);
      })
      .catch(() => {
        // Non-blocking fallback
      })
      .finally(() => {
        if (active) setNotificationsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [user, isPendingOwner, selectedBranchId, liveAnalyticsRefresh]);

  // Load branch intelligence & expiry overview summary for Owner and Branch Manager
  useEffect(() => {
    if (!user || isPendingOwner || user.role === 'cashier') {
      setBranchIntelligenceItems([]);
      setOverviewExpirySummary(null);
      return;
    }
    let active = true;
    const branchScope = user.branch_id ?? (selectedBranchId !== 'all' ? selectedBranchId : undefined);
    if (
      user.permissions.includes('forecasts:read') ||
      user.permissions.includes('inventory:read')
    ) {
      fetchBranchIntelligenceSummaryApi(branchScope)
        .then((res) => {
          if (active) setBranchIntelligenceItems(res.items);
        })
        .catch(() => {
          if (active) setBranchIntelligenceItems([]);
        });
      fetchExpiryAlertsApi({ branch_id: branchScope, only_alerts: true })
        .then((res) => {
          if (active) setOverviewExpirySummary(res);
        })
        .catch(() => {
          if (active) setOverviewExpirySummary(null);
        });
    }
    return () => {
      active = false;
    };
  }, [user, isPendingOwner, selectedBranchId, liveAnalyticsRefresh]);

  const handleSyncNotifications = async () => {
    if (!user) return;
    setNotificationsSyncing(true);
    try {
      const branchScope = user.branch_id ?? (selectedBranchId !== 'all' ? selectedBranchId : undefined);
      await syncNotificationsApi(branchScope);
      const res = await fetchNotificationsApi({ branch_id: branchScope, sync: false, limit: 60 });
      setNotifications(res.items);
      setUnreadNotificationCount(res.unread_count);
    } finally {
      setNotificationsSyncing(false);
    }
  };

  const handleMarkNotificationRead = async (id: number, isRead: boolean) => {
    try {
      const updated = await markNotificationReadApi(id, isRead);
      setNotifications((prev) => prev.map((n) => (n.id === id ? updated : n)));
      setUnreadNotificationCount((prev) =>
        isRead ? Math.max(0, prev - 1) : prev + 1
      );
    } catch {
      // ignore transient error
    }
  };

  const handleMarkAllNotificationsRead = async () => {
    if (!user) return;
    const branchScope = user.branch_id ?? (selectedBranchId !== 'all' ? selectedBranchId : undefined);
    try {
      await markAllNotificationsReadApi(branchScope);
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadNotificationCount(0);
    } catch {
      // ignore
    }
  };

  // Load live low-stock & out-of-stock inventory + purchase suggestions from PostgreSQL
  useEffect(() => {
    if (!user || isPendingOwner || user.role === 'cashier') {
      setLiveLowStockItems([]);
      setLowStockError(null);
      setLowStockLoading(false);
      return;
    }

    const canReadInv = user.permissions.includes('inventory:read');
    const canViewSuggestions = user.permissions.includes('suggestions:view');
    if (!canReadInv && !canViewSuggestions) {
      setLiveLowStockItems([]);
      return;
    }

    let active = true;
    setLowStockLoading(true);
    setLowStockError(null);

    Promise.all([
      canReadInv
        ? fetchAllInventoryByState(effectiveBranchId, 'out_of_stock')
        : Promise.resolve([]),
      canReadInv
        ? fetchAllInventoryByState(effectiveBranchId, 'low_stock')
        : Promise.resolve([]),
      canViewSuggestions
        ? fetchPurchaseSuggestionsApi(effectiveBranchId)
        : Promise.resolve(null),
    ])
      .then(([outItems, lowItems, sugRes]) => {
        if (!active) return;
        const merged = buildLiveLowStockItems({
          outOfStockItems: outItems,
          lowStockItems: lowItems,
          suggestions: sugRes?.items ?? [],
          canViewCost: canViewInventoryCost,
        });
        setLiveLowStockItems(merged);
      })
      .catch((err) => {
        if (!active) return;
        setLiveLowStockItems([]);
        setLowStockError(
          err instanceof ApiError
            ? err.message
            : 'Unable to load live low-stock inventory from server.'
        );
      })
      .finally(() => {
        if (active) setLowStockLoading(false);
      });

    return () => {
      active = false;
    };
  }, [
    user,
    isPendingOwner,
    effectiveBranchId,
    canViewInventoryCost,
    liveAnalyticsRefresh,
  ]);

  useEffect(() => {
    if (!user || !canViewSalesAnalytics) {
      setLiveSummary(null);
      setLiveTrend(null);
      setLiveBranchComparison(null);
      setLiveProductSales(null);
      setLiveCategories(null);
      setLiveBills([]);
      setOverviewError(null);
      setOverviewLoading(false);
      return;
    }

    const interval =
      selectedDateRange === 'ytd'
        ? 'month'
        : selectedDateRange === '90d'
          ? 'week'
          : 'day';

    let active = true;
    setOverviewLoading(true);
    setOverviewError(null);

    Promise.all([
      fetchAnalyticsSummaryApi({
        branch_id: effectiveBranchId,
        date_range: selectedDateRange,
      }),
      fetchAnalyticsTrendApi({
        branch_id: effectiveBranchId,
        date_range: selectedDateRange,
        interval,
      }),
      fetchAnalyticsBranchesApi({
        branch_id: user.branch_id ? effectiveBranchId : 'all',
        date_range: selectedDateRange,
      }),
      fetchAnalyticsProductsApi({
        branch_id: effectiveBranchId,
        date_range: selectedDateRange,
        page: 1,
        page_size: 15,
      }),
      fetchAnalyticsCategoriesApi({
        branch_id: effectiveBranchId,
        date_range: selectedDateRange,
      }),
      fetchAnalyticsBillsApi({
        branch_id: effectiveBranchId,
        date_range: selectedDateRange,
        page: liveBillsPage,
        page_size: 5,
      }),
    ])
      .then(([sumRes, trendRes, brRes, prodRes, catRes, billsRes]) => {
        if (!active) return;
        setLiveSummary(sumRes);
        setLiveTrend(trendRes.items);
        setLiveBranchComparison(brRes.items);
        setLiveProductSales(prodRes.items);
        setLiveCategories(catRes.items);
        setLiveBills(billsRes.items);
        setLiveBillsTotal(billsRes.total);
        setLiveBillsTotalPages(billsRes.total_pages);
      })
      .catch((err) => {
        if (!active) return;
        setLiveSummary(null);
        setLiveTrend([]);
        setLiveBranchComparison([]);
        setLiveProductSales([]);
        setLiveCategories([]);
        setLiveBills([]);
        setOverviewError(
          err instanceof ApiError
            ? err.message
            : 'Unable to load dashboard analytics from backend.'
        );
      })
      .finally(() => {
        if (active) setOverviewLoading(false);
      });

    return () => {
      active = false;
    };
  }, [
    user,
    canViewSalesAnalytics,
    effectiveBranchId,
    selectedDateRange,
    liveBillsPage,
    liveAnalyticsRefresh,
  ]);

  // Load live festival demand alerts from PostgreSQL
  useEffect(() => {
    if (!user || isPendingOwner || !user.permissions.includes('alerts:view')) {
      setLiveFestivalSummaries(null);
      setLiveFestivalPaused(false);
      setFestivalError(null);
      return;
    }
    let active = true;
    setFestivalError(null);
    fetchFestivalAlertsApi({ branch_id: effectiveBranchId, horizon_days: 60 })
      .then((res) => {
        if (!active) return;
        setLiveFestivalSummaries(res.summaries);
        setLiveFestivalPaused(Boolean(res.replenishment_paused || res.is_stale_data));
      })
      .catch((err) => {
        if (!active) return;
        setLiveFestivalSummaries([]);
        setLiveFestivalPaused(false);
        setFestivalError(
          err instanceof ApiError ? err.message : 'Unable to load festival alerts.'
        );
      });
    return () => {
      active = false;
    };
  }, [user, isPendingOwner, effectiveBranchId, liveAnalyticsRefresh]);

  const handleBranchChange = (branchId: string) => {
    if (user?.branch_id) return;
    setSelectedBranchId(branchId);
  };

  const handleSelectSection = (section: NavSection) => {
    if (!user) return;
    if (!user.allowed_sections.includes(section)) {
      setActiveSection(user.default_section);
      return;
    }
    setActiveSection(section);
  };

  const activeBranches = liveBranches ?? [];

  const selectedBranch = useMemo(
    () => activeBranches.find((b) => b.id === effectiveBranchId),
    [activeBranches, effectiveBranchId]
  );

  const selectedDateMeta = useMemo(
    () =>
      DATE_RANGE_OPTIONS.find((d) => d.key === selectedDateRange) ??
      DATE_RANGE_OPTIONS[1],
    [selectedDateRange]
  );

  const scopeLabel = selectedBranch
    ? `${selectedBranch.code} · ${selectedBranch.name} · ${selectedDateMeta.label}`
    : activeBranches.length > 0
      ? `All ${activeBranches.length} Branches · ${selectedDateMeta.label}`
      : selectedDateMeta.label;

  const salesTrendData: SalesTrendPoint[] = useMemo(() => {
    if (!liveTrend) return [];
    return liveTrend.map((pt) => ({
      label: pt.label,
      sales: pt.net_sales,
      target: pt.target,
      previousSales: 0,
      grossProfit: pt.gross_profit ?? 0,
      orders: pt.orders,
    }));
  }, [liveTrend]);

  const branchChartData = useMemo(() => {
    if (!liveBranchComparison) return [];
    return liveBranchComparison.map((b) => ({
      id: b.branch_id,
      code: b.code,
      name: b.name
        .replace(' Flagship', '')
        .replace(' Central', '')
        .replace(' Hub', '')
        .replace(' Jubilee', '')
        .replace(' Westend', ''),
      fullName: b.name,
      city: b.city,
      status: b.status,
      actualSales: b.net_sales,
      targetSales: b.target_sales,
      grossProfit: b.gross_profit ?? 0,
      grossMarginPct: b.gross_margin_pct ?? 0,
      growthPct: 0,
      orders: b.orders_count,
      attainmentPct: Math.round(b.attainment_pct),
    }));
  }, [liveBranchComparison]);

  const topProducts: ProductPerformance[] = useMemo(() => {
    if (!liveProductSales) return [];
    return liveProductSales.map((p) => {
      const avail = p.available_stock ?? 0;
      const reorder = p.reorder_level ?? 0;
      return {
        id: p.sku,
        sku: p.sku,
        name: p.product_name,
        category: (p.category as ProductPerformance['category']) || 'Apparel',
        unitPrice: p.avg_selling_price,
        unitsSold: p.units_sold,
        availableStock: avail,
        reorderPoint: reorder,
        revenue: p.net_sales,
        marginPct: p.gross_margin_pct ?? 0,
        stockStatus:
          avail === 0
            ? 'Out of Stock'
            : avail <= reorder
              ? 'Low Stock'
              : 'In Stock',
        primaryBranchId: effectiveBranchId,
        trendPct: 0,
      };
    });
  }, [liveProductSales, effectiveBranchId]);

  const lowStockItems = useMemo(
    () =>
      effectiveBranchId === 'all'
        ? liveLowStockItems
        : liveLowStockItems.filter((item) => item.branchId === effectiveBranchId),
    [effectiveBranchId, liveLowStockItems]
  );

  const transfers = useMemo(
    () =>
      effectiveBranchId === 'all'
        ? transferList
        : transferList.filter(
            (t) =>
              t.fromBranchId === effectiveBranchId || t.toBranchId === effectiveBranchId
          ),
    [effectiveBranchId, transferList]
  );

  const festivalAlerts = useMemo(() => {
    if (!liveFestivalSummaries) return [];
    return liveFestivalSummaries.map<FestivalDemandAlert>((s) => ({
      id: s.summary_id,
      festivalName: s.festival_name,
      festivalDate: s.festival_date,
      dateWindow:
        s.start_date && s.end_date
          ? `${s.start_date} – ${s.end_date}`
          : s.festival_date,
      daysUntil: s.days_remaining,
      projectedLiftPct: Math.round(s.avg_uplift_pct),
      affectedCategories: s.affected_categories,
      affectedProducts: s.affected_products,
      impactedBranchIds: s.impacted_branch_ids,
      estimatedDemandUnits: Math.round(s.expected_demand_units),
      availableStockUnits: s.current_stock_units + s.incoming_po_units,
      suggestedOrderQty: s.suggested_order_qty,
      estimatedAdditionalRevenue: canViewInventoryCost
        ? Math.round(s.estimated_purchase_cost ?? 0)
        : 0,
      readinessStatus: s.readiness_status,
      actionSummary: `${s.festival_name} in ${s.days_remaining} days · ${s.sku_alert_count} branch-SKU alerts`,
    }));
  }, [liveFestivalSummaries, canViewInventoryCost]);

  const activeOverviewTransfers = useMemo(
    () =>
      transfers.filter(
        (t) =>
          !t.isInvalid &&
          !['Received', 'Cancelled', 'Rejected'].includes(t.status)
      ),
    [transfers]
  );

  const kpis: KpiSummary = useMemo(() => {
    const actionableFestivalCount = festivalAlerts.filter(
      (a) => a.readinessStatus === 'Action Required'
    ).length;
    const pendingTransferCount = activeOverviewTransfers.length;
    const criticalLowCount = lowStockItems.filter((i) => i.severity === 'Critical').length;

    if (!liveSummary) {
      return {
        ...EMPTY_KPI_SUMMARY,
        lowStockCount: lowStockItems.length,
        criticalStockCount: criticalLowCount,
        actionableAlertsCount:
          criticalLowCount + actionableFestivalCount + pendingTransferCount,
      };
    }

    const invVal = liveSummary.inventory.inventory_value;
    const curProfit = liveSummary.current.gross_profit;
    const annualTurnover =
      canViewInventoryCost &&
      invVal !== null &&
      invVal > 0 &&
      curProfit !== null
        ? Number(
            (
              ((liveSummary.current.net_sales - curProfit) *
                (365 / Math.max(1, selectedDateMeta.periodDays))) /
              invVal
            ).toFixed(1)
          )
        : null;
    return {
      totalSales: liveSummary.current.net_sales,
      previousSales: liveSummary.previous.net_sales,
      salesDeltaPct: liveSummary.deltas.net_sales_pct ?? 0,
      grossProfit: curProfit ?? 0,
      grossMarginPct: liveSummary.current.gross_margin_pct ?? 0,
      profitDeltaPct: liveSummary.deltas.gross_profit_pct ?? 0,
      totalOrders: liveSummary.current.total_orders,
      ordersDeltaPct: liveSummary.deltas.total_orders_pct ?? 0,
      avgOrderValue: liveSummary.current.average_bill_value,
      inventoryValue: invVal ?? 0,
      inventoryTurnover: annualTurnover,
      activeSkus: liveSummary.inventory.active_skus,
      lowStockCount: liveSummary.inventory.low_stock_count,
      criticalStockCount: criticalLowCount,
      actionableAlertsCount:
        criticalLowCount + actionableFestivalCount + pendingTransferCount,
    };
  }, [
    liveSummary,
    canViewInventoryCost,
    selectedDateMeta.periodDays,
    lowStockItems,
    festivalAlerts,
    activeOverviewTransfers,
  ]);

  const businessInsights = useMemo(
    () =>
      computeLiveBusinessInsights({
        summary: liveSummary,
        branchComparison: liveBranchComparison,
        categories: liveCategories,
        lowStockItems,
        festivalAlerts,
        festivalReplenishmentPaused: liveFestivalPaused,
        isSingleBranch: Boolean(user?.branch_id) || effectiveBranchId !== 'all',
        canViewProfit,
      }),
    [
      liveSummary,
      liveBranchComparison,
      liveCategories,
      lowStockItems,
      festivalAlerts,
      liveFestivalPaused,
      user?.branch_id,
      effectiveBranchId,
      canViewProfit,
    ]
  );

  const visibleBranches = useMemo(
    () =>
      user?.branch_id
        ? activeBranches.filter((b) => b.id === user.branch_id)
        : activeBranches,
    [user?.branch_id, activeBranches]
  );

  const handleRetryOverview = () => {
    setActionFeedback(null);
    setLiveAnalyticsRefresh((n) => n + 1);
  };

  const handleDraftLowStockPo = (item: LowStockItem) => {
    if (draftedLowStockKeys[item.id]) return;
    if (!user?.permissions.includes('purchase_orders:manage')) {
      setActionFeedback({
        type: 'error',
        message: 'You do not have permission to create purchase orders.',
      });
      return;
    }
    setActionFeedback(null);
    createPurchaseOrderV2Api({
      supplier_id: item.supplierId ?? null,
      supplier:
        item.supplier && item.supplier !== 'Unspecified supplier'
          ? item.supplier
          : 'Preferred Vendor',
      branch_id: item.branchId,
      source: 'Low Stock',
      submit_for_approval: false,
      items: [
        {
          ...(item.productId ? { product_id: item.productId } : {}),
          sku: item.sku,
          product_name: item.productName,
          ordered_quantity: item.recommendedOrderQty,
          ...(canViewInventoryCost && item.unitCost !== null
            ? { unit_cost: item.unitCost }
            : {}),
          tax_percentage: 12,
          discount_amount: 0,
        },
      ],
    })
      .then((created) => {
        setDraftedLowStockKeys((prev) => ({ ...prev, [item.id]: true }));
        setPurchaseOrders((prev) => [
          {
            id: created.id,
            poNumber: created.po_number,
            sku: created.sku,
            productName: created.product_name,
            branchId: created.branch_id,
            branchName: created.branch_name,
            supplier: created.supplier,
            quantity: created.quantity,
            totalCost: created.total_cost ?? 0,
            status:
              created.status === 'Received'
                ? 'Received'
                : created.status === 'Draft'
                  ? 'Draft'
                  : 'Submitted',
            etaDate: created.eta_date,
            source: 'Low Stock',
          },
          ...prev,
        ]);
        setActionFeedback({
          type: 'success',
          message: `Created draft ${created.po_number} for ${item.sku} at ${item.branchName}.`,
        });
        setLiveAnalyticsRefresh((n) => n + 1);
      })
      .catch((err) => {
        setActionFeedback({
          type: 'error',
          message:
            err instanceof ApiError
              ? err.message
              : 'Failed to create purchase order on backend.',
        });
      });
  };

  const handleDraftFestivalBufferPo = (_alert: FestivalDemandAlert) => {
    handleSelectSection('festival-alerts');
  };

  const handleExportSalesCsv = () => {
    const header = canViewProfit
      ? ['SKU', 'Product Name', 'Category', 'Units Sold', 'Revenue (INR)', 'Margin %', 'Status']
      : ['SKU', 'Product Name', 'Category', 'Units Sold', 'Revenue (INR)', 'Status'];
    downloadCsv(
      `stockly-sales-${effectiveBranchId}-${selectedDateRange}.csv`,
      header,
      topProducts.map((p) => {
        const base = [
          p.sku,
          `"${p.name.replace(/"/g, '""')}"`,
          p.category,
          String(p.unitsSold),
          String(p.revenue),
        ];
        return canViewProfit ? [...base, String(p.marginPct), p.stockStatus] : [...base, p.stockStatus];
      })
    );
  };

  const handleExportBranchesCsv = () => {
    if (!canViewProfit) return;
    downloadCsv(
      `stockly-branches-${selectedDateRange}.csv`,
      ['Code', 'Branch', 'City', 'Actual Sales', 'Target', 'Attainment %', 'Margin %', 'Orders'],
      branchChartData
        .filter((b) => effectiveBranchId === 'all' || b.id === effectiveBranchId)
        .map((b) => [
          b.code,
          `"${b.fullName}"`,
          `"${b.city}"`,
          String(b.actualSales),
          String(b.targetSales),
          String(b.attainmentPct),
          String(b.grossMarginPct),
          String(b.orders),
        ])
    );
  };

  const handleExportInventoryCsv = async () => {
    setActionFeedback(null);
    try {
      const canReadInv = Boolean(user?.permissions.includes('inventory:read'));
      const canViewSuggestions = Boolean(user?.permissions.includes('suggestions:view'));
      const [outItems, lowItems, sugRes] = await Promise.all([
        canReadInv
          ? fetchAllInventoryByState(effectiveBranchId, 'out_of_stock')
          : Promise.resolve([]),
        canReadInv
          ? fetchAllInventoryByState(effectiveBranchId, 'low_stock')
          : Promise.resolve([]),
        canViewSuggestions
          ? fetchPurchaseSuggestionsApi(effectiveBranchId)
          : Promise.resolve(null),
      ]);
      const exportRows = buildLiveLowStockItems({
        outOfStockItems: outItems,
        lowStockItems: lowItems,
        suggestions: sugRes?.items ?? [],
        canViewCost: canViewInventoryCost,
      });
      const header = canViewInventoryCost
        ? [
            'SKU',
            'Product',
            'Branch',
            'Supplier',
            'Current Stock',
            'Reorder Point',
            'Days Cover',
            'Suggested PO Qty',
            'Est. Unit Cost (INR)',
            'Severity',
          ]
        : [
            'SKU',
            'Product',
            'Branch',
            'Supplier',
            'Current Stock',
            'Reorder Point',
            'Days Cover',
            'Suggested PO Qty',
            'Severity',
          ];
      downloadCsv(
        `stockly-low-stock-${effectiveBranchId}.csv`,
        header,
        exportRows.map((i) => {
          const base = [
            i.sku,
            `"${i.productName.replace(/"/g, '""')}"`,
            `"${i.branchName.replace(/"/g, '""')}"`,
            `"${i.supplier.replace(/"/g, '""')}"`,
            String(i.currentStock),
            String(i.reorderPoint),
            i.daysRemaining !== null ? String(i.daysRemaining) : 'N/A',
            String(i.recommendedOrderQty),
          ];
          return canViewInventoryCost
            ? [...base, i.unitCost !== null ? String(i.unitCost) : 'N/A', i.severity]
            : [...base, i.severity];
        })
      );
    } catch (err) {
      setActionFeedback({
        type: 'error',
        message:
          err instanceof ApiError
            ? err.message
            : 'Unable to export live low-stock CSV right now.',
      });
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F5F6FC] text-[#7C849E]">
        <div className="flex items-center gap-2.5 text-xs font-medium">
          <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
          Verifying STOCKLY workspace session...
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <LoginPage
        onLogin={async (identifier, password) => {
          await login(identifier, password);
        }}
      />
    );
  }

  // Dedicated Pending / Rejected / Resubmission Workspace Verification Mode
  if (isPendingOwner) {
    return (
      <div className="min-h-screen bg-[#F5F6FC] text-[#0B1020]">
        <TopNav
          currentUser={user}
          onLogout={logout}
          activeSection="verification-onboarding"
          onSelectSection={handleSelectSection}
          branches={visibleBranches}
          selectedBranchId={effectiveBranchId}
          onBranchChange={handleBranchChange}
          selectedDateRange={selectedDateRange}
          onDateRangeChange={setSelectedDateRange}
          globalSearch={globalSearch}
          onGlobalSearchChange={setGlobalSearch}
          products={topProducts}
          lowStockItems={lowStockItems}
          festivalAlerts={festivalAlerts}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onExportCsv={handleExportSalesCsv}
          minimalNav={true}
        />
        <main className="mx-auto max-w-[1160px] px-4 py-6 sm:px-6">
          <VerificationOnboardingView />
        </main>
      </div>
    );
  }

  // Dedicated Cashier POS-Only Interface (No analytics or dashboard sidebar)
  if (user.role === 'cashier') {
    return (
      <div className="min-h-screen bg-[#F5F6FC] text-[#0B1020]">
        <TopNav
          currentUser={user}
          onLogout={logout}
          activeSection="pos-billing"
          onSelectSection={handleSelectSection}
          branches={visibleBranches}
          selectedBranchId={effectiveBranchId}
          onBranchChange={handleBranchChange}
          selectedDateRange={selectedDateRange}
          onDateRangeChange={setSelectedDateRange}
          globalSearch={globalSearch}
          onGlobalSearchChange={setGlobalSearch}
          products={topProducts}
          lowStockItems={lowStockItems}
          festivalAlerts={festivalAlerts}
          notifications={notifications}
          unreadNotificationCount={unreadNotificationCount}
          onMarkNotificationRead={handleMarkNotificationRead}
          onMarkAllNotificationsRead={handleMarkAllNotificationsRead}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onExportCsv={handleExportSalesCsv}
          posOnly={true}
        />
        <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
          <PosBillingView
            branches={visibleBranches}
            activeBranchId={effectiveBranchId}
            userBranchId={user.branch_id}
            products={topProducts}
          />
        </main>
      </div>
    );
  }

  const currentSection = user.allowed_sections.includes(activeSection)
    ? activeSection
    : user.default_section;

  return (
    <div className="min-h-screen bg-[#F5F6FC] text-[#0B1020]">
      <Sidebar
        activeSection={currentSection}
        allowedSections={user.allowed_sections}
        onSelectSection={handleSelectSection}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        lowStockCount={lowStockItems.length}
        poCount={purchaseOrders.filter((p) => p.status === 'Draft').length}
        alertCount={
          festivalAlerts.filter((a) => a.readinessStatus === 'Action Required').length
        }
        unreadNotificationCount={unreadNotificationCount}
        businessName={user.business_name}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div
        className={`flex min-h-screen flex-col transition-all duration-150 ${
          sidebarCollapsed ? 'lg:pl-[70px]' : 'lg:pl-60'
        }`}
      >
        <TopNav
          currentUser={user}
          onLogout={logout}
          activeSection={currentSection}
          onSelectSection={handleSelectSection}
          branches={visibleBranches}
          selectedBranchId={effectiveBranchId}
          onBranchChange={handleBranchChange}
          selectedDateRange={selectedDateRange}
          onDateRangeChange={setSelectedDateRange}
          globalSearch={globalSearch}
          onGlobalSearchChange={setGlobalSearch}
          products={topProducts}
          lowStockItems={lowStockItems}
          festivalAlerts={festivalAlerts}
          notifications={notifications}
          unreadNotificationCount={unreadNotificationCount}
          onMarkNotificationRead={handleMarkNotificationRead}
          onMarkAllNotificationsRead={handleMarkAllNotificationsRead}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onExportCsv={handleExportSalesCsv}
        />

        <main className="min-w-0 flex-1 px-4 py-5 sm:px-6">
          <div className="mx-auto max-w-[1440px] space-y-5">
            {actionFeedback && (
              <div
                role={actionFeedback.type === 'error' ? 'alert' : 'status'}
                className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-xs ${
                  actionFeedback.type === 'error'
                    ? 'border-rose-200 bg-rose-50 text-rose-800'
                    : 'border-emerald-200 bg-emerald-50 text-emerald-800'
                }`}
              >
                <div className="flex items-center gap-2">
                  {actionFeedback.type === 'error' ? (
                    <AlertCircle className="h-4 w-4 shrink-0" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  )}
                  <span>{actionFeedback.message}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setActionFeedback(null)}
                  className="shrink-0 font-medium underline hover:no-underline"
                >
                  Dismiss
                </button>
              </div>
            )}

            {currentSection === 'overview' && (
              <>
                {(overviewError ||
                  branchesError ||
                  lowStockError ||
                  festivalError ||
                  operationsError) && (
                  <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
                  >
                    <div className="flex items-center gap-2">
                      <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" />
                      <span>
                        {overviewError ||
                          lowStockError ||
                          branchesError ||
                          festivalError ||
                          operationsError}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={handleRetryOverview}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      Retry
                    </button>
                  </div>
                )}

                {overviewLoading && !liveSummary && !overviewError && (
                  <div className="flex items-center gap-2 rounded-xl border border-[#E4E7F2] bg-white px-4 py-2.5 text-xs text-[#7C849E]">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-[#6655E8]" />
                    <span>Loading live branch &amp; business telemetry...</span>
                  </div>
                )}

                {/* 1. Executive Summary Strip */}
                <ExecutiveSummaryStrip
                  kpis={kpis}
                  periodLabel={selectedDateMeta.shortLabel}
                  salesDeltaPct={liveSummary ? liveSummary.deltas.net_sales_pct : undefined}
                  profitDeltaPct={
                    liveSummary ? liveSummary.deltas.gross_profit_pct : undefined
                  }
                  profitBasis={liveSummary?.profit_basis}
                  canViewProfit={canViewProfit}
                  canViewInventoryCost={canViewInventoryCost}
                  onNavigate={handleSelectSection}
                />

                {/* 2. Charts: Sales Trend & Branch Performance */}
                <section
                  aria-label="Sales Trend and Branch Performance"
                  className="grid grid-cols-1 gap-5 xl:grid-cols-12"
                >
                  <div className="xl:col-span-7">
                    <SalesTrendChart
                      data={salesTrendData}
                      scopeLabel={scopeLabel}
                      canViewProfit={canViewProfit}
                    />
                  </div>
                  <div className="xl:col-span-5">
                    <BranchPerformanceChart
                      data={
                        user.branch_id
                          ? branchChartData.filter((b) => b.id === user.branch_id)
                          : branchChartData
                      }
                      selectedBranchId={effectiveBranchId}
                      onSelectBranch={user.branch_id ? undefined : handleBranchChange}
                    />
                  </div>
                </section>

                {/* 2b. Owner Multi-Branch Comparison OR Branch Manager Operational Strip */}
                <BranchIntelligenceComparisonPanel
                  isOwner={user.role === 'owner_admin'}
                  branchComparison={liveBranchComparison}
                  intelligenceItems={branchIntelligenceItems}
                  expirySummary={overviewExpirySummary}
                  canViewProfit={canViewProfit}
                  canViewInventoryCost={canViewInventoryCost}
                  onSelectBranch={user.branch_id ? undefined : handleBranchChange}
                  onNavigate={handleSelectSection}
                />

                {/* 3. Visual Branch Standings (Rank & Location Only — No Revenue Figures) */}
                {user.permissions.includes('branches:read_rankings') && (
                  <BranchRankingPanel
                    dateRange={selectedDateRange}
                    selectedBranchId={effectiveBranchId}
                    onSelectBranch={
                      user.branch_id
                        ? () => handleSelectSection('branch-performance')
                        : (branchId) => {
                            handleBranchChange(branchId);
                            handleSelectSection('branch-performance');
                          }
                    }
                  />
                )}

                {/* 4. Top-Selling Products & Category Sales / Business Insights */}
                <section
                  aria-label="Top Products and Category Contribution"
                  className="grid grid-cols-1 gap-5 xl:grid-cols-12"
                >
                  <div className="xl:col-span-8">
                    <TopProductsTable
                      products={topProducts}
                      externalSearch={globalSearch}
                      canViewProfit={canViewProfit}
                    />
                  </div>
                  <div className="xl:col-span-4 space-y-4">
                    {liveCategories && (
                      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
                        <div className="border-b border-[#ECEEF6] px-4 py-3">
                          <h2 className="text-sm font-semibold text-[#0B1020]">
                            Category Sales Breakdown
                          </h2>
                          <p className="text-xs text-[#7C849E]">
                            {canViewProfit
                              ? 'Net sales share and margin by category'
                              : 'Net sales share by category'}
                          </p>
                        </div>
                        <div className="divide-y divide-slate-100">
                          {liveCategories.length === 0 ? (
                            <p className="px-4 py-5 text-center text-xs text-slate-500">
                              No category sales in selected period.
                            </p>
                          ) : (
                            liveCategories.map((cat) => (
                              <div key={cat.category} className="px-4 py-2.5">
                                <div className="flex items-center justify-between text-xs">
                                  <span className="font-medium text-[#0B1020]">
                                    {cat.category}
                                  </span>
                                  <span className="font-semibold text-[#0B1020] tabular-nums">
                                    {formatCurrencyExact(cat.net_sales)}
                                  </span>
                                </div>
                                <div className="mt-1 flex items-center gap-2">
                                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#ECEEF6]">
                                    <div
                                      className="h-full rounded-full bg-[#6655E8]"
                                      style={{
                                        width: `${Math.min(100, Math.round(cat.share_pct))}%`,
                                      }}
                                    />
                                  </div>
                                  <span className="w-10 text-right text-[11px] text-[#7C849E] tabular-nums">
                                    {cat.share_pct}%
                                  </span>
                                </div>
                                <div className="mt-0.5 flex items-center justify-between text-[10px] text-[#7C849E] tabular-nums">
                                  <span>{formatNumber(cat.units_sold)} units</span>
                                  {canViewProfit && cat.gross_margin_pct !== null && (
                                    <span>
                                      {formatPercent(cat.gross_margin_pct)} margin
                                      {cat.profit_is_estimated ? ' (est.)' : ''}
                                    </span>
                                  )}
                                </div>
                              </div>
                            ))
                          )}
                        </div>
                      </section>
                    )}

                    {canViewProfit && (
                      <BusinessInsightsPanel
                        insights={businessInsights}
                        loading={overviewLoading && !liveSummary}
                        error={overviewError}
                        onRetry={handleRetryOverview}
                        onNavigate={handleSelectSection}
                      />
                    )}
                  </div>
                </section>

                {/* 4. Recent Completed Bills */}
                {liveSummary && (
                  <RecentBillsTable
                    bills={liveBills}
                    total={liveBillsTotal}
                    page={liveBillsPage}
                    totalPages={liveBillsTotalPages}
                    canViewProfit={canViewProfit}
                    onPageChange={setLiveBillsPage}
                    onCancelBill={(billId) => {
                      cancelPosBillApi(billId)
                        .then(() => setLiveAnalyticsRefresh((n) => n + 1))
                        .catch((err) => {
                          setActionFeedback({
                            type: 'error',
                            message:
                              err instanceof ApiError
                                ? err.message
                                : 'Unable to cancel bill.',
                          });
                        });
                    }}
                  />
                )}

                {/* 5. Low-Stock Inventory & Action Queue */}
                <section
                  aria-label="Low-Stock Inventory and Replenishment Queue"
                  className="grid grid-cols-1 gap-4 xl:grid-cols-12"
                >
                  <div className="xl:col-span-7">
                    <LowStockTable
                      items={lowStockItems}
                      draftedPoKeys={draftedLowStockKeys}
                      loading={lowStockLoading}
                      error={lowStockError}
                      onRetry={handleRetryOverview}
                      onDraftPo={handleDraftLowStockPo}
                    />
                  </div>
                  <div className="xl:col-span-5">
                    <InventoryActionPanel
                      lowStockItems={lowStockItems}
                      transfers={activeOverviewTransfers}
                      festivalAlerts={festivalAlerts}
                      draftedPoKeys={draftedLowStockKeys}
                      canViewCost={canViewInventoryCost}
                      loading={lowStockLoading}
                      error={lowStockError}
                      onRetry={handleRetryOverview}
                      onDraftPo={handleDraftLowStockPo}
                      onNavigate={handleSelectSection}
                    />
                  </div>
                </section>

                {/* 6. Upcoming Festival Demand Alert Panel */}
                <FestivalAlertsTable
                  alerts={festivalAlerts}
                  draftedAlertIds={draftedAlertIds}
                  onDraftFestivalBufferPo={handleDraftFestivalBufferPo}
                  onViewAll={() => handleSelectSection('festival-alerts')}
                />
              </>
            )}

            {currentSection === 'sales-analytics' && (
              <SalesAnalyticsView
                branchId={effectiveBranchId}
                dateRange={selectedDateRange}
                scopeLabel={scopeLabel}
                globalSearch={globalSearch}
                canViewProfit={canViewProfit}
              />
            )}

            {currentSection === 'branch-performance' && (
              <BranchesView
                branches={visibleBranches}
                selectedBranchId={effectiveBranchId}
                selectedDateRange={selectedDateRange}
                onSelectBranch={handleBranchChange}
                isBranchLocked={Boolean(user.branch_id)}
                showChart={true}
                canViewProfit={canViewProfit}
              />
            )}

            {currentSection === 'pos-billing' && (
              <PosBillingView
                branches={visibleBranches}
                activeBranchId={effectiveBranchId}
                userBranchId={user.branch_id}
                products={topProducts}
              />
            )}

            {currentSection === 'products-stock' && (
              <InventoryView
                currentUser={user}
                branches={visibleBranches}
                selectedBranchId={effectiveBranchId}
                kpis={kpis}
                lowStockItems={lowStockItems}
                products={topProducts}
                draftedPoKeys={draftedLowStockKeys}
                onDraftPo={handleDraftLowStockPo}
                globalSearch={globalSearch}
              />
            )}

            {currentSection === 'suppliers' && (
              <SuppliersView currentUser={user} globalSearch={globalSearch} />
            )}

            {currentSection === 'purchase-orders' && (
              <PurchaseOrdersView
                currentUser={user}
                branches={visibleBranches}
                selectedBranchId={effectiveBranchId}
                globalSearch={globalSearch}
              />
            )}

            {currentSection === 'stock-transfers' && (
              <StockTransfersView
                currentUser={user}
                selectedBranchId={effectiveBranchId}
                globalSearch={globalSearch}
                onTransferUpdated={() => setLiveAnalyticsRefresh((n) => n + 1)}
              />
            )}

            {currentSection === 'demand-forecasting' && (
              <DemandView
                currentUser={user}
                branches={visibleBranches}
                branchId={effectiveBranchId}
                trendData={salesTrendData}
                scopeLabel={scopeLabel}
                mode="forecasting"
                globalSearch={globalSearch}
                onPoCreated={() => setLiveAnalyticsRefresh((n) => n + 1)}
              />
            )}

            {currentSection === 'festival-alerts' && (
              <DemandView
                currentUser={user}
                branches={visibleBranches}
                branchId={effectiveBranchId}
                trendData={salesTrendData}
                scopeLabel={scopeLabel}
                mode="alerts"
                globalSearch={globalSearch}
                onPoCreated={() => setLiveAnalyticsRefresh((n) => n + 1)}
              />
            )}

            {currentSection === 'branches' && (
              <BranchesView
                branches={visibleBranches}
                selectedBranchId={effectiveBranchId}
                selectedDateRange={selectedDateRange}
                onSelectBranch={handleBranchChange}
                isBranchLocked={Boolean(user.branch_id)}
                showChart={false}
                canViewProfit={canViewProfit}
              />
            )}

            {currentSection === 'verification' && (
              <VerificationOnboardingView
                onWorkspaceUpdated={() => setLiveAnalyticsRefresh((n) => n + 1)}
              />
            )}

            {currentSection === 'notifications' && (
              <NotificationsView
                role={user.role}
                notifications={notifications}
                unreadCount={unreadNotificationCount}
                loading={notificationsLoading}
                syncing={notificationsSyncing}
                onSync={handleSyncNotifications}
                onMarkRead={handleMarkNotificationRead}
                onMarkAllRead={handleMarkAllNotificationsRead}
                onNavigateSection={handleSelectSection}
              />
            )}

            {currentSection === 'users' && (
              <UsersView
                branches={activeBranches.filter(
                  (b) =>
                    (b.isActive ?? true) &&
                    (b.verificationStatus ?? 'Approved') === 'Approved'
                )}
                currentUserId={user.id}
                businessName={user.business_name}
              />
            )}

            {currentSection === 'reports' && (
              <ReportsView
                userRole={user.role}
                onExportSalesCsv={handleExportSalesCsv}
                onExportBranchesCsv={handleExportBranchesCsv}
                onExportInventoryCsv={handleExportInventoryCsv}
              />
            )}

            {currentSection === 'settings' && <SettingsView />}
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;
