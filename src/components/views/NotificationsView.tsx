import { useMemo, useState } from 'react';
import {
  Bell,
  CheckCheck,
  RefreshCw,
  AlertTriangle,
  ArrowLeftRight,
  Clock,
  Sparkles,
  Package,
  Receipt,
  TrendingUp,
  Check,
  Filter,
} from 'lucide-react';
import type { NotificationRecord } from '../../types/notifications';
import type { UserRole } from '../../types/auth';
import type { NavSection } from '../../types/retail';

interface NotificationsViewProps {
  role: UserRole;
  notifications: NotificationRecord[];
  unreadCount: number;
  loading?: boolean;
  syncing?: boolean;
  onSync: () => void;
  onMarkRead: (id: number, isRead: boolean) => void;
  onMarkAllRead: () => void;
  onNavigateSection?: (section: NavSection) => void;
}

const CATEGORY_LABELS: Record<string, string> = {
  all: 'All Events',
  low_stock: 'Low Stock',
  shortage: 'Predicted Shortage',
  restock: 'Restocking',
  excess_inventory: 'Excess Inventory',
  expiry: 'Expiry Alerts',
  transfer: 'Transfers',
  demand_surge: 'Demand Surges',
  festival: 'Festival Demand',
  stock_movement: 'Stock Updates',
  branch_insight: 'Branch Performance',
  pos: 'POS Billing',
};

const SEVERITY_BADGE: Record<string, string> = {
  critical: 'bg-rose-50 text-rose-700 border-rose-200',
  high: 'bg-amber-50 text-amber-800 border-amber-200',
  medium: 'bg-indigo-50 text-[#4B3CC4] border-indigo-200',
  info: 'bg-slate-50 text-slate-600 border-slate-200',
};

function getCategoryIcon(category: string) {
  switch (category) {
    case 'transfer':
      return <ArrowLeftRight className="h-4 w-4 text-[#6655E8]" />;
    case 'expiry':
      return <Clock className="h-4 w-4 text-rose-600" />;
    case 'demand_surge':
    case 'festival':
    case 'branch_insight':
      return <TrendingUp className="h-4 w-4 text-emerald-600" />;
    case 'pos':
      return <Receipt className="h-4 w-4 text-[#6655E8]" />;
    case 'excess_inventory':
      return <Package className="h-4 w-4 text-amber-600" />;
    default:
      return <AlertTriangle className="h-4 w-4 text-rose-600" />;
  }
}

function getActionSection(category: string): NavSection | null {
  switch (category) {
    case 'transfer':
      return 'stock-transfers';
    case 'restock':
      return 'purchase-orders';
    case 'low_stock':
    case 'shortage':
    case 'excess_inventory':
    case 'expiry':
    case 'stock_movement':
      return 'products-stock';
    case 'demand_surge':
      return 'demand-forecasting';
    case 'festival':
      return 'festival-alerts';
    case 'branch_insight':
      return 'branch-performance';
    case 'pos':
      return 'pos-billing';
    default:
      return null;
  }
}

export function NotificationsView({
  role,
  notifications,
  unreadCount,
  loading = false,
  syncing = false,
  onSync,
  onMarkRead,
  onMarkAllRead,
  onNavigateSection,
}: NotificationsViewProps) {
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [readFilter, setReadFilter] = useState<'all' | 'unread' | 'resolved'>('all');

  const availableCategories = useMemo(() => {
    const present = new Set(notifications.map((n) => n.category));
    return ['all', ...Array.from(present).sort()];
  }, [notifications]);

  const filtered = useMemo(() => {
    return notifications.filter((item) => {
      if (categoryFilter !== 'all' && item.category !== categoryFilter) return false;
      if (readFilter === 'unread' && (item.is_read || item.status !== 'active')) return false;
      if (readFilter === 'resolved' && item.status !== 'resolved') return false;
      return true;
    });
  }, [notifications, categoryFilter, readFilter]);

  const activeCount = notifications.filter((n) => n.status === 'active').length;
  const criticalCount = notifications.filter(
    (n) => n.status === 'active' && (n.severity === 'critical' || n.severity === 'high')
  ).length;

  return (
    <div className="space-y-5">
      {/* Header Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-sm">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EEF0FF] text-[#6655E8]">
            <Bell className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-[16px] font-semibold text-[#0B1020]">
              Smart Notifications & Operational Alerts
            </h2>
            <p className="text-[12px] text-[#64748B]">
              {role === 'owner_admin'
                ? 'Company-wide inventory alerts, transfer updates, expiry warnings, and branch performance insights across all branches.'
                : role === 'branch_manager'
                  ? 'Branch-scoped operational alerts, restocking needs, expiry warnings, and incoming/outgoing stock transfers.'
                  : 'Real-time POS billing and cancellation notifications for your branch.'}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onSync}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#D8DDF0] bg-white px-3 py-2 text-[12px] font-medium text-[#1E293B] hover:bg-[#F8F9FC] disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            <span>{syncing ? 'Evaluating...' : 'Refresh Alerts'}</span>
          </button>
          <button
            type="button"
            onClick={onMarkAllRead}
            disabled={unreadCount === 0}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-3.5 py-2 text-[12px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-50"
          >
            <CheckCheck className="h-3.5 w-3.5" />
            <span>Mark All Read ({unreadCount})</span>
          </button>
        </div>
      </div>

      {/* Summary Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-[#E4E7F2] bg-white p-4">
          <div className="text-[11px] font-medium uppercase tracking-wide text-[#7C849E]">
            Unread Notifications
          </div>
          <div className="mt-1 text-2xl font-bold text-[#0B1020] tabular-nums">{unreadCount}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white p-4">
          <div className="text-[11px] font-medium uppercase tracking-wide text-[#7C849E]">
            Active Unresolved Events
          </div>
          <div className="mt-1 text-2xl font-bold text-[#0B1020] tabular-nums">{activeCount}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white p-4">
          <div className="text-[11px] font-medium uppercase tracking-wide text-[#7C849E]">
            Critical / High Priority
          </div>
          <div className="mt-1 text-2xl font-bold text-rose-600 tabular-nums">{criticalCount}</div>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <Filter className="mr-1 h-3.5 w-3.5 text-[#7C849E]" />
          {availableCategories.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategoryFilter(cat)}
              className={`rounded-lg px-2.5 py-1 text-[12px] font-medium transition-colors ${
                categoryFilter === cat
                  ? 'bg-[#6655E8] text-white'
                  : 'bg-[#F3F5FB] text-[#475569] hover:bg-[#E7EBF7]'
              }`}
            >
              {CATEGORY_LABELS[cat] || cat}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1 rounded-xl bg-[#F3F5FB] p-1">
          {(['all', 'unread', 'resolved'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setReadFilter(tab)}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold capitalize ${
                readFilter === tab ? 'bg-white text-[#0B1020] shadow-xs' : 'text-[#64748B]'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {/* Notification Feed */}
      <div className="space-y-3">
        {loading && notifications.length === 0 ? (
          <div className="rounded-2xl border border-[#E4E7F2] bg-white p-10 text-center text-[13px] text-[#7C849E]">
            Loading notifications from database...
          </div>
        ) : filtered.length === 0 ? (
          <div className="rounded-2xl border border-[#E4E7F2] bg-white p-10 text-center text-[13px] text-[#7C849E]">
            No notifications match the selected filter.
          </div>
        ) : (
          filtered.map((n) => {
            const targetSection = getActionSection(n.category);
            return (
              <div
                key={n.id}
                className={`rounded-2xl border bg-white p-4 transition-colors ${
                  !n.is_read && n.status === 'active'
                    ? 'border-[#C9C2FF] bg-[#FBFAFF]'
                    : 'border-[#E4E7F2]'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0 flex-1">
                    <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#F4F6FC]">
                      {getCategoryIcon(n.category)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {!n.is_read && n.status === 'active' && (
                          <span className="h-2 w-2 rounded-full bg-[#6655E8]" title="Unread" />
                        )}
                        <h3 className="text-[13px] font-semibold text-[#0B1020]">{n.title}</h3>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            SEVERITY_BADGE[n.severity] || SEVERITY_BADGE.info
                          }`}
                        >
                          {n.severity}
                        </span>
                        {n.branch_name && (
                          <span className="rounded-full bg-[#F1F5F9] px-2 py-0.5 text-[10px] font-medium text-[#334155]">
                            {n.branch_name}
                          </span>
                        )}
                        <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                          <Sparkles className="h-2.5 w-2.5 text-[#6655E8]" />
                          {n.explanation_type === 'shap_ml' ? 'SHAP (ML)' : 'Rule-Based'}
                        </span>
                        {n.status === 'resolved' && (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                            Resolved
                          </span>
                        )}
                      </div>

                      <p className="mt-1 text-[12px] text-[#334155]">{n.message}</p>

                      {n.explanation_summary && (
                        <div className="mt-2 rounded-xl border border-[#E9ECF6] bg-[#F8FAFC] px-3 py-2 text-[11px] text-[#475569]">
                          <span className="font-semibold text-[#0B1020]">Why: </span>
                          {n.explanation_summary}
                        </div>
                      )}

                      {n.recommended_action && (
                        <div className="mt-1.5 text-[11px] font-medium text-[#4B3CC4]">
                          Recommended Action: {n.recommended_action}
                        </div>
                      )}

                      <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] text-[#7C849E]">
                        <span>{CATEGORY_LABELS[n.category] || n.category}</span>
                        <span>•</span>
                        <span>{new Date(n.updated_at || n.created_at).toLocaleString()}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    {targetSection && onNavigateSection && (
                      <button
                        type="button"
                        onClick={() => onNavigateSection(targetSection)}
                        className="rounded-lg border border-[#D8DDF0] px-2.5 py-1.5 text-[11px] font-medium text-[#334155] hover:bg-[#F5F6FC]"
                      >
                        Open Section
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onMarkRead(n.id, !n.is_read)}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                        n.is_read
                          ? 'border border-[#E4E7F2] text-[#64748B] hover:bg-[#F8FAFC]'
                          : 'bg-[#EEF0FF] text-[#4B3CC4] hover:bg-[#E1DEFF]'
                      }`}
                    >
                      <Check className="h-3 w-3" />
                      <span>{n.is_read ? 'Read' : 'Mark Read'}</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
