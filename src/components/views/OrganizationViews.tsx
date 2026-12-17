import { useEffect, useState } from 'react';
import { Check, Download, Mail } from 'lucide-react';
import type { EmployeeRecord } from '../../types/retail';
import type { UserRole } from '../../types/auth';
import { fetchSettingsApi, updateSettingsApi } from '../../services/api';

interface EmployeesViewProps {
  employees: EmployeeRecord[];
  globalSearch: string;
}

export function EmployeesView({ employees, globalSearch }: EmployeesViewProps) {
  const q = globalSearch.trim().toLowerCase();
  const filtered = employees.filter(
    (e) =>
      !q ||
      e.name.toLowerCase().includes(q) ||
      e.role.toLowerCase().includes(q) ||
      e.branchName.toLowerCase().includes(q) ||
      e.empCode.toLowerCase().includes(q)
  );

  return (
    <div className="rounded-lg border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Retail Operations Staff</h2>
          <p className="text-xs text-slate-500">
            Branch managers, inventory planners, and store leadership directory
          </p>
        </div>
        <span className="text-xs font-medium text-slate-500 tabular-nums">
          {filtered.length} personnel
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[700px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">Employee</th>
              <th className="px-3 py-2.5">Role & Dept</th>
              <th className="px-3 py-2.5">Branch</th>
              <th className="px-3 py-2.5">Shift</th>
              <th className="px-3 py-2.5">Contact</th>
              <th className="px-4 py-2.5 text-right">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {filtered.map((emp) => (
              <tr key={emp.id} className="hover:bg-slate-50/70">
                <td className="px-4 py-2.5">
                  <div className="font-medium text-slate-900">{emp.name}</div>
                  <div className="font-mono text-[11px] text-slate-500">{emp.empCode}</div>
                </td>
                <td className="px-3 py-2.5">
                  <div className="text-slate-800">{emp.role}</div>
                  <div className="text-[11px] text-slate-500">{emp.department}</div>
                </td>
                <td className="px-3 py-2.5 text-slate-700">{emp.branchName}</td>
                <td className="px-3 py-2.5 text-slate-600">{emp.shift}</td>
                <td className="px-3 py-2.5">
                  <span className="inline-flex items-center gap-1 text-[11px] text-slate-600">
                    <Mail className="h-3 w-3 text-slate-400" />
                    {emp.email}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-right">
                  <span
                    className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      emp.status === 'Active'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-amber-50 text-amber-700'
                    }`}
                  >
                    {emp.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface ReportsViewProps {
  userRole: UserRole;
  onExportSalesCsv: () => void;
  onExportBranchesCsv: () => void;
  onExportInventoryCsv: () => void;
}

export function ReportsView({
  userRole,
  onExportSalesCsv,
  onExportBranchesCsv,
  onExportInventoryCsv,
}: ReportsViewProps) {
  const isOwner = userRole === 'owner_admin';
  const reports = [
    ...(isOwner
      ? [
          {
            id: 'rep-sales',
            title: 'SKU Sales & Margin Report',
            description:
              'Filtered unit volume, gross revenue, and margin % across top-performing products.',
            format: 'CSV',
            onDownload: onExportSalesCsv,
          },
          {
            id: 'rep-branch',
            title: 'Multi-Branch Performance Summary',
            description:
              'Store-level actual revenue, quota attainment %, gross margin, and order counts.',
            format: 'CSV',
            onDownload: onExportBranchesCsv,
          },
        ]
      : userRole === 'branch_manager'
        ? [
            {
              id: 'rep-sales',
              title: 'Branch SKU Sales Summary',
              description:
                'Filtered unit volume and net sales revenue across products sold in your assigned branch.',
              format: 'CSV',
              onDownload: onExportSalesCsv,
            },
          ]
        : []),
    {
      id: 'rep-inv',
      title: 'Low-Stock & Reorder Action Sheet',
      description:
        'Flagged SKUs below reorder threshold with recommended PO quantities and supplier info.',
      format: 'CSV',
      onDownload: onExportInventoryCsv,
    },
  ];

  return (
    <div className="rounded-lg border border-slate-200 bg-white">
      <div className="border-b border-slate-200 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-900">Operational Reports</h2>
        <p className="text-xs text-slate-500">
          Export structured datasets reflecting your active branch and date range filters
        </p>
      </div>
      <div className="divide-y divide-slate-100">
        {reports.map((rep) => (
          <div
            key={rep.id}
            className="flex flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between"
          >
            <div>
              <h3 className="text-xs font-semibold text-slate-900">{rep.title}</h3>
              <p className="mt-0.5 text-xs text-slate-500">{rep.description}</p>
            </div>
            <button
              type="button"
              onClick={rep.onDownload}
              className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:text-slate-900 sm:self-auto"
            >
              <Download className="h-3.5 w-3.5 text-slate-500" />
              Download {rep.format}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

export function SettingsView() {
  const [safetyCoverDays, setSafetyCoverDays] = useState(5);
  const [autoDraftFestivalPos, setAutoDraftFestivalPos] = useState(true);
  const [defaultTaxRatePct, setDefaultTaxRatePct] = useState(12);
  const [safetyServiceLevelZ, setSafetyServiceLevelZ] = useState(1.65);
  const [defaultLeadTimeDays, setDefaultLeadTimeDays] = useState(4);
  const [defaultLeadTimeStdDays, setDefaultLeadTimeStdDays] = useState(1.5);
  const [excessStockDaysThreshold, setExcessStockDaysThreshold] = useState(45);
  const [expiryWarningDays, setExpiryWarningDays] = useState(30);
  const [expiryCriticalDays, setExpiryCriticalDays] = useState(7);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    fetchSettingsApi()
      .then((cfg) => {
        setSafetyCoverDays(cfg.safety_cover_days);
        setAutoDraftFestivalPos(cfg.auto_draft_festival_pos);
        setDefaultTaxRatePct(cfg.default_tax_rate_pct);
        if (cfg.safety_service_level_z !== undefined) setSafetyServiceLevelZ(cfg.safety_service_level_z);
        if (cfg.default_lead_time_days !== undefined) setDefaultLeadTimeDays(cfg.default_lead_time_days);
        if (cfg.default_lead_time_std_days !== undefined) setDefaultLeadTimeStdDays(cfg.default_lead_time_std_days);
        if (cfg.excess_stock_days_threshold !== undefined) setExcessStockDaysThreshold(cfg.excess_stock_days_threshold);
        if (cfg.expiry_warning_days !== undefined) setExpiryWarningDays(cfg.expiry_warning_days);
        if (cfg.expiry_critical_days !== undefined) setExpiryCriticalDays(cfg.expiry_critical_days);
      })
      .catch(() => {
        // fallback to defaults
      });
  }, []);

  const handleSave = async () => {
    setErrorMsg(null);
    if (expiryCriticalDays >= expiryWarningDays) {
      setErrorMsg('Critical expiry days must be strictly less than warning expiry days.');
      return;
    }
    setSaving(true);
    try {
      await updateSettingsApi({
        safety_cover_days: safetyCoverDays,
        auto_draft_festival_pos: autoDraftFestivalPos,
        default_tax_rate_pct: defaultTaxRatePct,
        safety_service_level_z: safetyServiceLevelZ,
        default_lead_time_days: defaultLeadTimeDays,
        default_lead_time_std_days: defaultLeadTimeStdDays,
        excess_stock_days_threshold: excessStockDaysThreshold,
        expiry_warning_days: expiryWarningDays,
        expiry_critical_days: expiryCriticalDays,
      });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to save settings.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl rounded-lg border border-slate-200 bg-white">
      <div className="border-b border-slate-200 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-900">Workspace, Intelligence &amp; Alert Thresholds</h2>
        <p className="text-xs text-slate-500">
          Configure inventory alert triggers, safety stock parameters, expiry windows, and POS tax defaults (Owner only)
        </p>
      </div>

      <div className="divide-y divide-slate-100 p-4 space-y-4">
        {errorMsg && (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {errorMsg}
          </div>
        )}

        <div className="flex items-center justify-between gap-4 pb-3">
          <div>
            <label htmlFor="safety-days" className="block text-xs font-medium text-slate-900">
              Critical Low-Stock Threshold (Days of Cover)
            </label>
            <p className="text-[11px] text-slate-500">
              Flag SKUs as Critical when remaining inventory falls under this threshold
            </p>
          </div>
          <input
            id="safety-days"
            type="number"
            min={1}
            max={30}
            value={safetyCoverDays}
            onChange={(e) => setSafetyCoverDays(Number(e.target.value) || 1)}
            className="h-8 w-24 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-3">
          <div>
            <label htmlFor="service-z" className="block text-xs font-medium text-slate-900">
              Safety Stock Service Level Z-Score (e.g. 1.65 = 95%)
            </label>
            <p className="text-[11px] text-slate-500">
              Controls statistical buffer height when computing safety stock from demand &amp; lead-time variance
            </p>
          </div>
          <input
            id="service-z"
            type="number"
            min={0.5}
            max={3.5}
            step={0.05}
            value={safetyServiceLevelZ}
            onChange={(e) => setSafetyServiceLevelZ(Number(e.target.value) || 1.65)}
            className="h-8 w-24 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-3">
          <div>
            <label htmlFor="fallback-lt" className="block text-xs font-medium text-slate-900">
              Fallback Lead Time Mean / Std Dev (Days)
            </label>
            <p className="text-[11px] text-slate-500">
              Clearly labeled configurable fallback used when a SKU has no historical received PO lead-time data
            </p>
          </div>
          <div className="flex items-center gap-2">
            <input
              id="fallback-lt"
              type="number"
              min={1}
              max={60}
              value={defaultLeadTimeDays}
              onChange={(e) => setDefaultLeadTimeDays(Number(e.target.value) || 1)}
              className="h-8 w-20 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums"
              title="Mean lead time days"
            />
            <span className="text-xs text-slate-400">±</span>
            <input
              type="number"
              min={0}
              max={30}
              step={0.1}
              value={defaultLeadTimeStdDays}
              onChange={(e) => setDefaultLeadTimeStdDays(Number(e.target.value) || 0)}
              className="h-8 w-20 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums"
              title="Lead time std dev days"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-3">
          <div>
            <label htmlFor="excess-days" className="block text-xs font-medium text-slate-900">
              Excess Inventory Cover Threshold (Days)
            </label>
            <p className="text-[11px] text-slate-500">
              Detect slow-moving / overstocked SKUs exceeding this days-of-cover threshold
            </p>
          </div>
          <input
            id="excess-days"
            type="number"
            min={14}
            max={365}
            value={excessStockDaysThreshold}
            onChange={(e) => setExcessStockDaysThreshold(Number(e.target.value) || 45)}
            className="h-8 w-24 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums"
          />
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-3">
          <div>
            <label htmlFor="expiry-warn" className="block text-xs font-medium text-slate-900">
              Expiry Alert Periods (Critical / Warning Days)
            </label>
            <p className="text-[11px] text-slate-500">
              Threshold windows for &ldquo;Expiring Soon&rdquo; and &ldquo;Approaching Expiry&rdquo; alerts on tracked batches
            </p>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="number"
              min={1}
              max={60}
              value={expiryCriticalDays}
              onChange={(e) => setExpiryCriticalDays(Number(e.target.value) || 1)}
              className="h-8 w-20 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums"
              title="Critical days"
            />
            <span className="text-xs text-slate-400">/</span>
            <input
              id="expiry-warn"
              type="number"
              min={2}
              max={365}
              value={expiryWarningDays}
              onChange={(e) => setExpiryWarningDays(Number(e.target.value) || 30)}
              className="h-8 w-20 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums"
              title="Warning days"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-3">
          <div>
            <label htmlFor="default-tax" className="block text-xs font-medium text-slate-900">
              POS Default GST Rate (%)
            </label>
            <p className="text-[11px] text-slate-500">
              Applied automatically to newly created POS bills across all branches
            </p>
          </div>
          <input
            id="default-tax"
            type="number"
            min={0}
            max={28}
            step={0.5}
            value={defaultTaxRatePct}
            onChange={(e) => setDefaultTaxRatePct(Number(e.target.value) || 0)}
            className="h-8 w-24 rounded-md border border-slate-200 px-2.5 text-right text-xs font-medium text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-between gap-4 pt-3 pb-2">
          <div>
            <p className="text-xs font-medium text-slate-900">
              Festival Buffer Recommendations
            </p>
            <p className="text-[11px] text-slate-500">
              Automatically surface suggested order quantities 30 days ahead of seasonal peaks
            </p>
          </div>
          <input
            type="checkbox"
            checked={autoDraftFestivalPos}
            onChange={(e) => setAutoDraftFestivalPos(e.target.checked)}
            aria-label="Enable festival buffer recommendations"
            className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-600"
          />
        </div>

        <div className="flex items-center justify-end gap-3 pt-4">
          {saved && (
            <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
              <Check className="h-3.5 w-3.5" />
              Preferences saved
            </span>
          )}
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="rounded-md bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {saving ? 'Saving...' : 'Save Preferences'}
          </button>
        </div>
      </div>
    </div>
  );
}
