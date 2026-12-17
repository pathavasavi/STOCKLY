import type {
  BranchComparisonItem,
  CategorySalesItem,
  SalesSummaryResponse,
} from '../types/analytics';
import type { InventoryItemRecord } from '../types/inventory';
import type { PurchaseSuggestionRecord } from '../types/purchasing';
import type {
  BusinessInsight,
  FestivalDemandAlert,
  LowStockItem,
} from '../types/retail';

const intFormatter = new Intl.NumberFormat('en-IN', {
  maximumFractionDigits: 0,
});

function formatInt(value: number): string {
  return intFormatter.format(value);
}

function formatPct(value: number): string {
  return `${value.toFixed(1)}%`;
}

export interface BuildLowStockParams {
  outOfStockItems: InventoryItemRecord[];
  lowStockItems: InventoryItemRecord[];
  suggestions: PurchaseSuggestionRecord[];
  canViewCost: boolean;
}

/**
 * Merge live PostgreSQL low-stock & out-of-stock inventory rows with computed
 * purchase suggestions so the Overview queue and CSV export stay 100% live
 * without synthetic placeholders or leaked cost fields.
 */
export function buildLiveLowStockItems({
  outOfStockItems,
  lowStockItems,
  suggestions,
  canViewCost,
}: BuildLowStockParams): LowStockItem[] {
  const sugByKey = new Map<string, PurchaseSuggestionRecord>();
  for (const sug of suggestions) {
    sugByKey.set(`${sug.branch_id}::${sug.product_id}`, sug);
  }

  const seenKeys = new Set<string>();
  const merged: LowStockItem[] = [];

  for (const inv of [...outOfStockItems, ...lowStockItems]) {
    const key = `${inv.branch_id}::${inv.product_id}`;
    if (seenKeys.has(key)) continue;
    seenKeys.add(key);

    const sug = sugByKey.get(key);
    const reorderPoint = Math.max(
      inv.minimum_stock_level,
      inv.reorder_level,
      sug?.reorder_level ?? 0
    );
    const recommendedOrderQty = sug
      ? sug.suggested_order_qty
      : Math.max(1, Math.max(reorderPoint * 2, inv.minimum_stock_level + 10) - inv.available_quantity);

    const daysRemaining =
      sug && sug.daily_velocity > 0
        ? Math.max(0, Math.round(inv.available_quantity / sug.daily_velocity))
        : null;

    const severity: 'Critical' | 'Low' =
      inv.available_quantity === 0 ||
      sug?.severity === 'Critical' ||
      (daysRemaining !== null && daysRemaining <= 3)
        ? 'Critical'
        : 'Low';

    merged.push({
      id: `${inv.branch_id}-${inv.sku}`,
      productId: inv.product_id,
      sku: inv.sku,
      productName: inv.product_name,
      category: inv.category,
      branchId: inv.branch_id,
      branchName: inv.branch_name,
      currentStock: inv.available_quantity,
      reorderPoint,
      incomingStock: sug?.incoming_stock ?? 0,
      recommendedOrderQty,
      daysRemaining,
      unitCost: canViewCost ? (sug?.unit_cost ?? inv.cost_price ?? null) : null,
      supplierId: sug?.preferred_supplier_id ?? null,
      supplier: sug?.preferred_supplier_name || 'Unspecified supplier',
      basisLabel: sug?.basis_label,
      isPausedStalePos: sug?.is_paused_stale_pos ?? false,
      severity,
    });
  }

  for (const sug of suggestions) {
    const key = `${sug.branch_id}::${sug.product_id}`;
    if (seenKeys.has(key)) continue;
    seenKeys.add(key);

    const daysRemaining =
      sug.daily_velocity > 0
        ? Math.max(0, Math.round(sug.current_stock / sug.daily_velocity))
        : null;

    merged.push({
      id: `${sug.branch_id}-${sug.sku}`,
      productId: sug.product_id,
      sku: sug.sku,
      productName: sug.product_name,
      category: sug.category,
      branchId: sug.branch_id,
      branchName: sug.branch_name,
      currentStock: sug.current_stock,
      reorderPoint: Math.max(sug.minimum_stock_level, sug.reorder_level),
      incomingStock: sug.incoming_stock,
      recommendedOrderQty: sug.suggested_order_qty,
      daysRemaining,
      unitCost: canViewCost ? sug.unit_cost : null,
      supplierId: sug.preferred_supplier_id ?? null,
      supplier: sug.preferred_supplier_name || 'Unspecified supplier',
      basisLabel: sug.basis_label,
      isPausedStalePos: sug.is_paused_stale_pos ?? false,
      severity: sug.severity,
    });
  }

  return merged.sort((a, b) => {
    if (a.severity !== b.severity) {
      return a.severity === 'Critical' ? -1 : 1;
    }
    if (a.currentStock !== b.currentStock) {
      return a.currentStock - b.currentStock;
    }
    return a.productName.localeCompare(b.productName);
  });
}

export interface ComputeLiveInsightsParams {
  summary: SalesSummaryResponse | null;
  branchComparison: BranchComparisonItem[] | null;
  categories: CategorySalesItem[] | null;
  lowStockItems: LowStockItem[];
  festivalAlerts: FestivalDemandAlert[];
  festivalReplenishmentPaused?: boolean;
  isSingleBranch: boolean;
  canViewProfit: boolean;
}

/**
 * Derive BusinessInsights directly from fetched live API summaries.
 * Returns [] when data is insufficient so the UI renders "Not enough data yet"
 * instead of hardcoded placeholder narrative.
 */
export function computeLiveBusinessInsights({
  summary,
  branchComparison,
  categories,
  lowStockItems,
  festivalAlerts,
  festivalReplenishmentPaused = false,
  isSingleBranch,
  canViewProfit,
}: ComputeLiveInsightsParams): BusinessInsight[] {
  if (!summary || !canViewProfit) {
    return [];
  }

  const insights: BusinessInsight[] = [];

  if (!isSingleBranch && branchComparison && branchComparison.length >= 2) {
    const active = branchComparison.filter((b) => b.net_sales > 0 || b.target_sales > 0);
    if (active.length >= 2) {
      const sortedByAttainment = [...active].sort(
        (a, b) => b.attainment_pct - a.attainment_pct
      );
      const leader = sortedByAttainment[0];
      const trailing = sortedByAttainment[sortedByAttainment.length - 1];
      if (leader && leader.net_sales > 0) {
        const hasTargets = active.some((b) => b.target_sales > 0);
        insights.push({
          id: 'live-ins-branch',
          category: 'Branch',
          title: `${leader.name} leads store performance`,
          detail: hasTargets
            ? `${leader.name} reached ${Math.round(leader.attainment_pct)}% of target quota across ${formatInt(leader.orders_count)} orders, while ${trailing.name} is at ${Math.round(trailing.attainment_pct)}%.`
            : `${leader.name} generated ${formatInt(leader.orders_count)} completed orders in this period.`,
          metricBadge: hasTargets
            ? `${Math.round(leader.attainment_pct)}% target`
            : `${formatInt(leader.orders_count)} orders`,
          tone: leader.attainment_pct >= 90 ? 'positive' : 'neutral',
          targetSection: 'branch-performance',
        });
      }
    }
  }

  if (categories && categories.length > 0 && summary.current.net_sales > 0) {
    const topCategory = categories[0];
    const marginSnippet =
      topCategory.gross_margin_pct !== null
        ? ` with ${formatPct(topCategory.gross_margin_pct)} margin`
        : '';
    insights.push({
      id: 'live-ins-margin',
      category: 'Margin',
      title: `${topCategory.category} is the top revenue category`,
      detail: `${formatInt(topCategory.units_sold)} units sold (${topCategory.share_pct}% of net sales)${marginSnippet}.`,
      metricBadge: `${topCategory.share_pct}% share`,
      tone: 'positive',
      targetSection: 'sales-analytics',
    });
  }

  if (lowStockItems.length > 0) {
    const criticalCount = lowStockItems.filter((i) => i.severity === 'Critical').length;
    const pausedCount = lowStockItems.filter((i) => i.isPausedStalePos).length;
    const leadItem = lowStockItems[0];
    const totalSuggestedUnits = lowStockItems.reduce(
      (sum, item) => sum + item.recommendedOrderQty,
      0
    );
    const pausedNote =
      pausedCount > 0 ? ` (${pausedCount} demand items paused due to stale POS).` : '.';
    insights.push({
      id: 'live-ins-inventory',
      category: 'Inventory',
      title:
        criticalCount > 0
          ? `${criticalCount} critical SKU${criticalCount === 1 ? '' : 's'} need immediate stock`
          : `${lowStockItems.length} SKU${lowStockItems.length === 1 ? '' : 's'} below reorder threshold`,
      detail: `Priority item: ${leadItem.productName} (${leadItem.branchName}) at ${leadItem.currentStock} units. Static/actionable replenishment: +${formatInt(totalSuggestedUnits)} units${pausedNote}`,
      metricBadge: `${lowStockItems.length} flagged`,
      tone: 'warning',
      targetSection: 'products-stock',
    });
  }

  if (festivalAlerts.length > 0) {
    const prioritizedAlert =
      festivalAlerts.find((a) => a.readinessStatus === 'Action Required') ?? festivalAlerts[0];
    const coveragePct =
      prioritizedAlert.estimatedDemandUnits > 0
        ? Math.min(
            100,
            Math.round(
              (prioritizedAlert.availableStockUnits / prioritizedAlert.estimatedDemandUnits) * 100
            )
          )
        : 0;
    let detail: string;
    let metricBadge: string;
    let tone: BusinessInsight['tone'];
    if (festivalReplenishmentPaused) {
      detail = `Replenishment paused (stale POS data; ${formatInt(prioritizedAlert.availableStockUnits)} on-hand/incoming vs ${formatInt(prioritizedAlert.estimatedDemandUnits)} est. seasonal units). Sync recent POS sales before ordering buffer stock.`;
      metricBadge = 'Paused (Stale POS)';
      tone = 'warning';
    } else if (prioritizedAlert.suggestedOrderQty > 0) {
      detail = `Recommended buffer of +${formatInt(prioritizedAlert.suggestedOrderQty)} units across ${prioritizedAlert.affectedCategories.slice(0, 2).join(', ') || 'seasonal categories'}.`;
      metricBadge = `+${prioritizedAlert.projectedLiftPct}% lift`;
      tone = prioritizedAlert.readinessStatus === 'Action Required' ? 'warning' : 'positive';
    } else if (prioritizedAlert.readinessStatus === 'Stocked') {
      detail = `Current inventory and incoming orders cover +${prioritizedAlert.projectedLiftPct}% projected seasonal demand.`;
      metricBadge = `+${prioritizedAlert.projectedLiftPct}% lift`;
      tone = 'positive';
    } else {
      detail = `Available stock covers ${coveragePct}% of ${formatInt(prioritizedAlert.estimatedDemandUnits)} est. seasonal demand (${prioritizedAlert.readinessStatus}). Review Festival Alerts for details.`;
      metricBadge = prioritizedAlert.readinessStatus;
      tone = 'warning';
    }
    insights.push({
      id: 'live-ins-forecast',
      category: 'Forecast',
      title: `${prioritizedAlert.festivalName} begins in ${prioritizedAlert.daysUntil} days`,
      detail,
      metricBadge,
      tone,
      targetSection: 'festival-alerts',
    });
  }

  return insights;
}
