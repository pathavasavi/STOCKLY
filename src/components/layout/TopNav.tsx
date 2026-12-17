import { useState, useRef, useEffect } from 'react';
import {
  Search,
  Building2,
  Calendar,
  Bell,
  Download,
  Menu,
  ChevronDown,
  Check,
  AlertTriangle,
  CalendarClock,
  LogOut,
  Lock,
  Store,
} from 'lucide-react';
import type {
  Branch,
  DateRangeKey,
  FestivalDemandAlert,
  LowStockItem,
  NavSection,
  ProductPerformance,
} from '../../types/retail';
import type { NotificationRecord } from '../../types/notifications';
import type { AuthenticatedUser } from '../../types/auth';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';
import { StocklyMark } from '../common/StocklyLogo';

interface TopNavProps {
  currentUser: AuthenticatedUser;
  onLogout: () => void;
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  branches: Branch[];
  selectedBranchId: string;
  onBranchChange: (branchId: string) => void;
  selectedDateRange: DateRangeKey;
  onDateRangeChange: (range: DateRangeKey) => void;
  globalSearch: string;
  onGlobalSearchChange: (q: string) => void;
  products: ProductPerformance[];
  lowStockItems: LowStockItem[];
  festivalAlerts: FestivalDemandAlert[];
  notifications?: NotificationRecord[];
  unreadNotificationCount?: number;
  onMarkNotificationRead?: (id: number, isRead: boolean) => void;
  onMarkAllNotificationsRead?: () => void;
  onOpenMobileMenu: () => void;
  onExportCsv: () => void;
  posOnly?: boolean;
  minimalNav?: boolean;
}

const SECTION_LABELS: Record<NavSection, { group: string; title: string }> = {
  overview: { group: 'Executive', title: 'Overview' },
  'sales-analytics': { group: 'Executive', title: 'Sales Analytics' },
  'branch-performance': { group: 'Executive', title: 'Branch Ranking & KPIs' },
  'pos-billing': { group: 'Operations', title: 'POS Billing' },
  'products-stock': { group: 'Operations', title: 'Products & Stock' },
  suppliers: { group: 'Operations', title: 'Suppliers' },
  'purchase-orders': { group: 'Operations', title: 'Purchase Orders' },
  'stock-transfers': { group: 'Operations', title: 'Stock Transfers' },
  'demand-forecasting': { group: 'Intelligence', title: 'Demand Forecasting' },
  'festival-alerts': { group: 'Intelligence', title: 'Festival Alerts' },
  notifications: { group: 'Intelligence', title: 'Notifications & Alerts' },
  branches: { group: 'Workspace', title: 'Branches & Rankings' },
  verification: { group: 'Workspace', title: 'Business & Branch Verification' },
  'verification-review': { group: 'Workspace', title: 'Workspace Verification' },
  'verification-onboarding': { group: 'Workspace', title: 'Workspace Verification' },
  employees: { group: 'Workspace', title: 'Employees' },
  users: { group: 'Workspace', title: 'Team Access' },
  reports: { group: 'System', title: 'Reports' },
  settings: { group: 'System', title: 'Settings' },
};

const DATE_RANGES: { key: DateRangeKey; label: string }[] = [
  { key: '7d', label: 'Last 7 days' },
  { key: '30d', label: 'Last 30 days' },
  { key: '90d', label: 'Last 90 days' },
  { key: 'ytd', label: 'Year to date' },
];

export function TopNav({
  currentUser,
  onLogout,
  activeSection,
  onSelectSection,
  branches,
  selectedBranchId,
  onBranchChange,
  selectedDateRange,
  onDateRangeChange,
  globalSearch,
  onGlobalSearchChange,
  products,
  lowStockItems,
  festivalAlerts,
  notifications = [],
  unreadNotificationCount,
  onMarkNotificationRead,
  onMarkAllNotificationsRead,
  onOpenMobileMenu,
  onExportCsv,
  posOnly = false,
  minimalNav = false,
}: TopNavProps) {
  const [branchMenuOpen, setBranchMenuOpen] = useState(false);
  const [dateMenuOpen, setDateMenuOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [searchFocused, setSearchFocused] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);

  const branchRef = useRef<HTMLDivElement>(null);
  const dateRef = useRef<HTMLDivElement>(null);
  const notifRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  const canViewAllBranches = currentUser.permissions.includes('branches:read_all');
  const isCashier = posOnly || currentUser.role === 'cashier';
  const showAnalyticsControls = !isCashier && !minimalNav;

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (branchRef.current && !branchRef.current.contains(e.target as Node)) {
        setBranchMenuOpen(false);
      }
      if (dateRef.current && !dateRef.current.contains(e.target as Node)) {
        setDateMenuOpen(false);
      }
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
      }
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setSearchFocused(false);
      }
      if (profileRef.current && !profileRef.current.contains(e.target as Node)) {
        setProfileMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const currentBranchLabel =
    selectedBranchId === 'all' && canViewAllBranches
      ? 'All Branches'
      : branches.find((b) => b.id === selectedBranchId)?.name ||
        currentUser.branch_name ||
        'Assigned Branch';

  const currentDateLabel =
    DATE_RANGES.find((d) => d.key === selectedDateRange)?.label || 'Last 30 days';

  const sectionMeta = SECTION_LABELS[activeSection] || {
    group: 'STOCKLY',
    title: 'Workspace',
  };

  const quickSearchResults =
    showAnalyticsControls && globalSearch.trim().length > 1
      ? products
          .filter(
            (p) =>
              p.name.toLowerCase().includes(globalSearch.toLowerCase()) ||
              p.sku.toLowerCase().includes(globalSearch.toLowerCase()) ||
              p.category.toLowerCase().includes(globalSearch.toLowerCase())
          )
          .slice(0, 6)
      : [];

  const activeNotifications = notifications.filter((n) => n.status === 'active');
  const badgeCount =
    unreadNotificationCount !== undefined
      ? unreadNotificationCount
      : notifications.length > 0
        ? activeNotifications.filter((n) => !n.is_read).length
        : lowStockItems.filter((i) => i.severity === 'Critical').length +
          festivalAlerts.filter((a) => a.readinessStatus === 'Action Required').length;

  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-[#1A233E] bg-[#0B1020] px-4 text-white lg:px-6 print:hidden">
      {/* Left: Brand (for standalone layouts) or Breadcrumb + Mobile trigger */}
      <div className="flex items-center gap-3 min-w-0">
        {!isCashier && !minimalNav && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="rounded-xl p-1.5 text-[#A99BFF] hover:bg-[#151C30] hover:text-white lg:hidden"
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </button>
        )}

        {(isCashier || minimalNav) && (
          <div className="flex items-center gap-2.5 pr-3 border-r border-[#1E2744]">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#8E7CFF]/40 bg-gradient-to-br from-[#161D3A] via-[#10162E] to-[#0B1020] shadow-[0_4px_12px_rgba(102,85,232,0.35)]">
              <StocklyMark className="h-[19px] w-[19px]" />
            </div>
            <div className="hidden sm:block leading-tight">
              <div className="text-[14px] font-semibold tracking-tight text-white">
                STOCKLY
              </div>
              <div className="text-[10px] font-medium text-[#7C849E]">
                {isCashier ? 'POS Register' : currentUser.business_name || 'Workspace'}
              </div>
            </div>
          </div>
        )}

        <div className="hidden sm:flex items-center gap-2 text-[13px] min-w-0">
          <span className="text-[#7C849E]">{sectionMeta.group}</span>
          <span className="text-[#3C4668]">/</span>
          <span className="font-semibold text-white truncate">{sectionMeta.title}</span>
        </div>

        <span className="sm:hidden text-[14px] font-semibold text-white truncate">
          {sectionMeta.title}
        </span>

        {isCashier && (
          <div className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-[#242F52] bg-[#151C30] px-3 py-1 text-[11px] font-medium text-[#A99BFF]">
            <Store className="h-3.5 w-3.5 text-[#6655E8]" />
            <span>{currentUser.branch_name || 'Assigned Branch'}</span>
          </div>
        )}
      </div>

      {/* Right: Search, Controls, Notifications, Profile */}
      <div className="flex items-center gap-2">
        {showAnalyticsControls && (
          <>
            {/* Global Search */}
            <div ref={searchRef} className="relative hidden md:block">
              <div className="flex items-center rounded-xl border border-[#242F52] bg-[#151C30] px-3 py-1.5 text-[12px] focus-within:border-[#6655E8] focus-within:ring-2 focus-within:ring-[#6655E8]/25 transition-all">
                <Search className="h-3.5 w-3.5 text-[#7C849E] mr-2 shrink-0" />
                <input
                  type="text"
                  value={globalSearch}
                  onFocus={() => setSearchFocused(true)}
                  onChange={(e) => {
                    onGlobalSearchChange(e.target.value);
                    setSearchFocused(true);
                  }}
                  placeholder="Search SKU, barcode, product..."
                  className="w-44 xl:w-56 bg-transparent text-white placeholder-[#7C849E] focus:outline-none"
                />
                {globalSearch && (
                  <button
                    type="button"
                    onClick={() => onGlobalSearchChange('')}
                    className="text-[11px] text-[#7C849E] hover:text-white ml-1"
                  >
                    Clear
                  </button>
                )}
              </div>

              {searchFocused && quickSearchResults.length > 0 && (
                <div className="absolute right-0 mt-2 w-80 rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl py-2 z-50 text-[#0B1020]">
                  <div className="px-3.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                    Matching Products
                  </div>
                  {quickSearchResults.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => {
                        onGlobalSearchChange(p.sku);
                        onSelectSection('products-stock');
                        setSearchFocused(false);
                      }}
                      className="flex w-full items-center justify-between px-3.5 py-2 text-left hover:bg-[#F5F6FC] transition-colors"
                    >
                      <div className="min-w-0 pr-2">
                        <div className="truncate text-[12px] font-semibold text-[#0B1020]">
                          {p.name}
                        </div>
                        <div className="text-[11px] text-[#7C849E] font-mono">
                          {p.sku} · {p.category}
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="text-[12px] font-semibold text-[#0B1020] tabular-nums">
                          {formatCurrencyExact(p.unitPrice)}
                        </div>
                        <div className="text-[10px] text-[#7C849E] tabular-nums">
                          {formatNumber(p.availableStock)} units
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Branch Selector */}
            <div ref={branchRef} className="relative">
              {canViewAllBranches ? (
                <button
                  type="button"
                  onClick={() => {
                    setBranchMenuOpen((v) => !v);
                    setDateMenuOpen(false);
                    setNotifOpen(false);
                    setProfileMenuOpen(false);
                  }}
                  className="flex items-center gap-1.5 rounded-xl border border-[#242F52] bg-[#151C30] px-3 py-1.5 text-[12px] font-medium text-white hover:border-[#6655E8]/60 transition-colors"
                >
                  <Building2 className="h-3.5 w-3.5 text-[#A99BFF]" />
                  <span className="max-w-[130px] truncate">{currentBranchLabel}</span>
                  <ChevronDown className="h-3.5 w-3.5 text-[#7C849E]" />
                </button>
              ) : (
                <div
                  title="Branch access is scoped to your assigned store"
                  className="flex items-center gap-1.5 rounded-xl border border-[#242F52] bg-[#151C30] px-3 py-1.5 text-[12px] font-medium text-[#D5D9EC]"
                >
                  <Lock className="h-3.5 w-3.5 text-[#A99BFF]" />
                  <span className="max-w-[135px] truncate">{currentBranchLabel}</span>
                </div>
              )}

              {canViewAllBranches && branchMenuOpen && (
                <div className="absolute right-0 mt-2 w-60 rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl py-1.5 z-50 text-[#0B1020]">
                  <button
                    type="button"
                    onClick={() => {
                      onBranchChange('all');
                      setBranchMenuOpen(false);
                    }}
                    className="flex w-full items-center justify-between px-3.5 py-2 text-[12px] hover:bg-[#F5F6FC]"
                  >
                    <span className="font-semibold text-[#0B1020]">All Branches ({branches.length})</span>
                    {selectedBranchId === 'all' && <Check className="h-3.5 w-3.5 text-[#6655E8]" />}
                  </button>
                  <div className="my-1 border-t border-[#ECEEF6]" />
                  {branches.map((branch) => (
                    <button
                      key={branch.id}
                      type="button"
                      onClick={() => {
                        onBranchChange(branch.id);
                        setBranchMenuOpen(false);
                      }}
                      className="flex w-full items-center justify-between px-3.5 py-2 text-left text-[12px] hover:bg-[#F5F6FC]"
                    >
                      <div className="min-w-0 pr-2">
                        <div className="truncate font-medium text-[#0B1020]">{branch.name}</div>
                        <div className="text-[10px] text-[#7C849E]">{branch.city}</div>
                      </div>
                      {selectedBranchId === branch.id && (
                        <Check className="h-3.5 w-3.5 text-[#6655E8] shrink-0" />
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Date Range Picker */}
            <div ref={dateRef} className="relative hidden sm:block">
              <button
                type="button"
                onClick={() => {
                  setDateMenuOpen((v) => !v);
                  setBranchMenuOpen(false);
                  setNotifOpen(false);
                  setProfileMenuOpen(false);
                }}
                className="flex items-center gap-1.5 rounded-xl border border-[#242F52] bg-[#151C30] px-3 py-1.5 text-[12px] font-medium text-white hover:border-[#6655E8]/60 transition-colors"
              >
                <Calendar className="h-3.5 w-3.5 text-[#A99BFF]" />
                <span>{currentDateLabel}</span>
                <ChevronDown className="h-3.5 w-3.5 text-[#7C849E]" />
              </button>

              {dateMenuOpen && (
                <div className="absolute right-0 mt-2 w-44 rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl py-1.5 z-50 text-[#0B1020]">
                  {DATE_RANGES.map((dr) => (
                    <button
                      key={dr.key}
                      type="button"
                      onClick={() => {
                        onDateRangeChange(dr.key);
                        setDateMenuOpen(false);
                      }}
                      className="flex w-full items-center justify-between px-3.5 py-2 text-[12px] hover:bg-[#F5F6FC]"
                    >
                      <span>{dr.label}</span>
                      {selectedDateRange === dr.key && (
                        <Check className="h-3.5 w-3.5 text-[#6655E8]" />
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Export Button */}
            <button
              type="button"
              onClick={onExportCsv}
              className="hidden xl:flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#5746DB] shadow-[0_4px_14px_rgba(102,85,232,0.4)] transition-colors"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export</span>
            </button>
          </>
        )}

        {/* Role-scoped Notifications Bell (visible to Owner, Branch Manager, and Cashier) */}
        {!minimalNav && (
          <div ref={notifRef} className="relative">
            <button
              type="button"
              onClick={() => {
                setNotifOpen((v) => !v);
                setBranchMenuOpen(false);
                setDateMenuOpen(false);
                setProfileMenuOpen(false);
              }}
              className="relative flex h-9 w-9 items-center justify-center rounded-xl border border-[#242F52] bg-[#151C30] text-[#A99BFF] hover:border-[#6655E8]/60 hover:text-white transition-colors"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              {badgeCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#6655E8] px-1 text-[10px] font-bold text-white ring-2 ring-[#0B1020]">
                  {badgeCount > 99 ? '99+' : badgeCount}
                </span>
              )}
            </button>

            {notifOpen && (
              <div className="absolute right-0 mt-2 w-96 max-w-[calc(100vw-2rem)] rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl z-50 text-[#0B1020] overflow-hidden">
                <div className="flex items-center justify-between border-b border-[#ECEEF6] px-4 py-2.5">
                  <span className="text-[12px] font-semibold text-[#0B1020]">
                    {isCashier ? 'POS & Register Alerts' : 'Smart Operational Notifications'}
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] font-medium text-[#6655E8]">
                      {badgeCount} unread
                    </span>
                    {onMarkAllNotificationsRead && badgeCount > 0 && (
                      <button
                        type="button"
                        onClick={onMarkAllNotificationsRead}
                        className="text-[11px] font-semibold text-[#475569] hover:text-[#6655E8]"
                      >
                        Mark all
                      </button>
                    )}
                  </div>
                </div>
                <div className="max-h-80 overflow-y-auto divide-y divide-[#F1F3F9]">
                  {notifications.length > 0 ? (
                    notifications.slice(0, 8).map((n) => (
                      <button
                        key={n.id}
                        type="button"
                        onClick={() => {
                          if (!n.is_read && onMarkNotificationRead) {
                            onMarkNotificationRead(n.id, true);
                          }
                          if (!isCashier) {
                            onSelectSection('notifications');
                          }
                          setNotifOpen(false);
                        }}
                        className={`flex w-full items-start gap-2.5 px-4 py-2.5 text-left hover:bg-[#F5F6FC] ${
                          !n.is_read ? 'bg-[#FBFAFF]' : ''
                        }`}
                      >
                        {n.category === 'festival' ? (
                          <CalendarClock className="h-4 w-4 text-[#6655E8] shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle
                            className={`h-4 w-4 shrink-0 mt-0.5 ${
                              n.severity === 'critical'
                                ? 'text-rose-500'
                                : n.severity === 'high'
                                  ? 'text-amber-500'
                                  : 'text-[#6655E8]'
                            }`}
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="truncate text-[12px] font-semibold text-[#0B1020]">
                              {n.title}
                            </span>
                            {!n.is_read && (
                              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#6655E8]" />
                            )}
                          </div>
                          <div className="line-clamp-2 text-[11px] text-[#475569]">{n.message}</div>
                          <div className="mt-0.5 text-[10px] text-[#7C849E]">
                            {n.branch_name ? `${n.branch_name} · ` : ''}
                            {new Date(n.updated_at || n.created_at).toLocaleString()}
                          </div>
                        </div>
                      </button>
                    ))
                  ) : (
                    <>
                      {lowStockItems.slice(0, 3).map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onSelectSection('products-stock');
                            setNotifOpen(false);
                          }}
                          className="flex w-full items-start gap-2.5 px-4 py-2.5 text-left hover:bg-[#F5F6FC]"
                        >
                          <AlertTriangle className="h-4 w-4 text-rose-500 shrink-0 mt-0.5" />
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-medium text-[#0B1020]">
                              {item.productName}
                            </div>
                            <div className="text-[11px] text-[#7C849E]">
                              {item.branchName} · {item.currentStock} left (min {item.reorderPoint})
                            </div>
                          </div>
                        </button>
                      ))}
                      {lowStockItems.length === 0 && (
                        <div className="px-4 py-6 text-center text-[12px] text-[#7C849E]">
                          No unread notifications right now.
                        </div>
                      )}
                    </>
                  )}
                </div>
                {!isCashier && (
                  <button
                    type="button"
                    onClick={() => {
                      onSelectSection('notifications');
                      setNotifOpen(false);
                    }}
                    className="w-full border-t border-[#ECEEF6] bg-[#F8F9FC] px-4 py-2 text-center text-[11px] font-semibold text-[#6655E8] hover:bg-[#F1F3FC]"
                  >
                    Open Notifications Center
                  </button>
                )}
              </div>
            )}
          </div>
        )}

        {/* User Profile & Logout */}
        <div ref={profileRef} className="relative pl-2 border-l border-[#1E2744]">
          <button
            type="button"
            onClick={() => {
              setProfileMenuOpen((v) => !v);
              setBranchMenuOpen(false);
              setDateMenuOpen(false);
              setNotifOpen(false);
            }}
            className="flex items-center gap-2.5 rounded-xl px-2 py-1 hover:bg-[#151C30] transition-colors"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-[#6655E8] to-[#A99BFF] text-[11px] font-bold text-white">
              {currentUser.full_name
                .split(' ')
                .map((part) => part[0])
                .join('')
                .slice(0, 2)
                .toUpperCase()}
            </div>
            <div className="hidden xl:block text-left leading-tight">
              <div className="text-[12px] font-semibold text-white max-w-[130px] truncate">
                {currentUser.full_name}
              </div>
              <div className="text-[10px] font-medium text-[#A99BFF]">
                {currentUser.role_label}
              </div>
            </div>
            <ChevronDown className="h-3.5 w-3.5 text-[#7C849E]" />
          </button>

          {profileMenuOpen && (
            <div className="absolute right-0 mt-2 w-64 rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl py-2 z-50 text-[#0B1020]">
              <div className="px-4 py-2.5 border-b border-[#ECEEF6]">
                <div className="text-[13px] font-semibold text-[#0B1020]">
                  {currentUser.full_name}
                </div>
                <div className="text-[11px] text-[#7C849E]">{currentUser.email}</div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <span className="inline-flex items-center rounded-full bg-[#6655E8]/10 px-2 py-0.5 text-[10px] font-semibold text-[#6655E8]">
                    {currentUser.role_label}
                  </span>
                  {currentUser.branch_name && (
                    <span className="inline-flex items-center rounded-full bg-[#F5F6FC] px-2 py-0.5 text-[10px] font-medium text-[#0B1020] border border-[#E4E7F2]">
                      {currentUser.branch_name}
                    </span>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  setProfileMenuOpen(false);
                  onLogout();
                }}
                className="flex w-full items-center gap-2 px-4 py-2.5 text-[12px] font-semibold text-rose-600 hover:bg-rose-50 transition-colors"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Sign Out</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
