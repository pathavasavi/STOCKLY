import {
  LayoutDashboard,
  TrendingUp,
  Store,
  Package,
  Truck,
  ClipboardList,
  ArrowLeftRight,
  BrainCircuit,
  CalendarClock,
  Receipt,
  Building2,
  ShieldCheck,
  FileBarChart,
  Settings,
  ChevronLeft,
  ChevronRight,
  X,
  BadgeCheck,
  Bell,
} from 'lucide-react';
import { NavSection } from '../../types/retail';
import { StocklyLogo } from '../common/StocklyLogo';

interface SidebarProps {
  activeSection: NavSection;
  allowedSections: NavSection[];
  onSelectSection: (section: NavSection) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  lowStockCount: number;
  poCount: number;
  alertCount: number;
  unreadNotificationCount?: number;
  businessName?: string | null;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

interface NavItem {
  id: NavSection;
  label: string;
  icon: typeof LayoutDashboard;
  badge?: number;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

export function Sidebar({
  activeSection,
  allowedSections,
  onSelectSection,
  collapsed,
  onToggleCollapse,
  lowStockCount,
  poCount,
  alertCount,
  unreadNotificationCount = 0,
  businessName,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const allowedSet = new Set<NavSection>(allowedSections);

  const allMainGroups: NavGroup[] = [
    {
      label: 'Executive',
      items: [
        { id: 'overview', label: 'Overview', icon: LayoutDashboard },
        { id: 'sales-analytics', label: 'Sales Analytics', icon: TrendingUp },
        { id: 'branch-performance', label: 'Branch Ranking & KPIs', icon: Store },
      ],
    },
    {
      label: 'Operations',
      items: [
        { id: 'pos-billing', label: 'POS Billing', icon: Receipt },
        {
          id: 'products-stock',
          label: 'Products & Stock',
          icon: Package,
          badge: lowStockCount,
        },
        { id: 'suppliers', label: 'Suppliers', icon: Truck },
        {
          id: 'purchase-orders',
          label: 'Purchase Orders',
          icon: ClipboardList,
          badge: poCount,
        },
        { id: 'stock-transfers', label: 'Stock Transfers', icon: ArrowLeftRight },
      ],
    },
    {
      label: 'Intelligence',
      items: [
        { id: 'demand-forecasting', label: 'Demand Forecasting', icon: BrainCircuit },
        {
          id: 'festival-alerts',
          label: 'Festival Alerts',
          icon: CalendarClock,
          badge: alertCount,
        },
        {
          id: 'notifications',
          label: 'Notifications',
          icon: Bell,
          badge: unreadNotificationCount,
        },
      ],
    },
    {
      label: 'Workspace',
      items: [
        { id: 'branches', label: 'Branches & Rankings', icon: Building2 },
        { id: 'verification', label: 'Verification', icon: BadgeCheck },
        { id: 'users', label: 'Team Access', icon: ShieldCheck },
      ],
    },
  ];

  const mainGroups = allMainGroups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => allowedSet.has(item.id)),
    }))
    .filter((group) => group.items.length > 0);

  const rawUtilityItems: NavItem[] = [
    { id: 'reports', label: 'Reports', icon: FileBarChart },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];
  const utilityItems: NavItem[] = rawUtilityItems.filter((item) =>
    allowedSet.has(item.id)
  );

  const renderNavItem = (item: NavItem) => {
    const Icon = item.icon;
    const isActive = activeSection === item.id;
    return (
      <button
        key={item.id}
        type="button"
        onClick={() => {
          onSelectSection(item.id);
          onCloseMobile();
        }}
        title={collapsed ? item.label : undefined}
        className={`group relative flex w-full items-center gap-3 rounded-xl px-3 py-2 text-[13px] font-medium transition-all duration-150 ${
          isActive
            ? 'bg-[#6655E8] text-white shadow-[0_6px_20px_-6px_rgba(102,85,232,0.75)]'
            : 'text-[#A6AFC9] hover:bg-[#151C30] hover:text-white'
        }`}
      >
        <Icon
          className={`h-4 w-4 shrink-0 transition-colors ${
            isActive ? 'text-white' : 'text-[#7C849E] group-hover:text-[#A99BFF]'
          }`}
          strokeWidth={1.85}
        />
        {!collapsed && (
          <>
            <span className="flex-1 truncate text-left">{item.label}</span>
            {typeof item.badge === 'number' && item.badge > 0 && (
              <span
                className={`inline-flex min-w-[20px] items-center justify-center rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                  isActive
                    ? 'bg-white/20 text-white'
                    : 'bg-[#1F2945] text-[#A99BFF]'
                }`}
              >
                {item.badge}
              </span>
            )}
          </>
        )}
      </button>
    );
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#0B1020] text-white border-r border-[#1A233E]">
      {/* Brand Header */}
      <div className="flex h-16 shrink-0 items-center justify-between border-b border-[#1A233E] px-4">
        <StocklyLogo
          size="md"
          showWordmark={!collapsed}
          subtitle={!collapsed ? businessName || 'One Platform. Every Branch.' : undefined}
          className="overflow-hidden"
        />
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-lg p-1 text-[#7C849E] hover:bg-[#151C30] hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Main Navigation Groups */}
      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {mainGroups.map((group) => (
          <div key={group.label}>
            {!collapsed && (
              <div className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-[#7C849E]">
                {group.label}
              </div>
            )}
            <div className="space-y-1">{group.items.map(renderNavItem)}</div>
          </div>
        ))}
      </nav>

      {/* Utility Footer */}
      <div className="shrink-0 border-t border-[#1A233E] bg-[#0B1020] p-3 space-y-1">
        {utilityItems.map(renderNavItem)}

        <button
          type="button"
          onClick={onToggleCollapse}
          className="hidden lg:flex w-full items-center gap-3 rounded-xl px-3 py-2 text-[12px] font-medium text-[#7C849E] hover:bg-[#151C30] hover:text-white transition-colors mt-1"
        >
          {collapsed ? (
            <ChevronRight className="h-4 w-4 shrink-0" />
          ) : (
            <>
              <ChevronLeft className="h-4 w-4 shrink-0" />
              <span>Collapse Menu</span>
            </>
          )}
        </button>
      </div>
    </div>
  );

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-[#0B1020]/60 backdrop-blur-xs lg:hidden"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 transition-all duration-200 lg:hidden ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        } w-64`}
      >
        {sidebarContent}
      </aside>

      <aside
        className={`hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:flex lg:flex-col transition-all duration-200 ${
          collapsed ? 'lg:w-[70px]' : 'lg:w-60'
        }`}
      >
        {sidebarContent}
      </aside>
    </>
  );
}
