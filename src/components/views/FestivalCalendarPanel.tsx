import { useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Loader2,
  Plus,
  Tags,
  Trash2,
  X,
} from 'lucide-react';
import type {
  FestivalRecord,
  LearnedFestivalUpliftRecord,
} from '../../types/forecasting';
import {
  ApiError,
  createFestivalApi,
  replaceFestivalMappingsApi,
  upsertFestivalOccurrenceApi,
} from '../../services/api';

interface FestivalCalendarPanelProps {
  festivals: FestivalRecord[];
  learnedUplifts: LearnedFestivalUpliftRecord[];
  availableCategories: string[];
  canManage: boolean;
  onRefresh: () => void;
}

export function FestivalCalendarPanel({
  festivals,
  learnedUplifts,
  availableCategories,
  canManage,
  onRefresh,
}: FestivalCalendarPanelProps) {
  const [selectedYear, setSelectedYear] = useState<number>(2026);
  const [regionFilter, setRegionFilter] = useState<string>('All');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Occurrence modal
  const [editingDateFest, setEditingDateFest] = useState<FestivalRecord | null>(null);
  const [occYear, setOccYear] = useState<number>(2026);
  const [occDate, setOccDate] = useState<string>('');
  const [occStart, setOccStart] = useState<string>('');
  const [occEnd, setOccEnd] = useState<string>('');
  const [occNotes, setOccNotes] = useState<string>('');
  const [savingOcc, setSavingOcc] = useState(false);

  // Category mapping modal
  const [editingMapFest, setEditingMapFest] = useState<FestivalRecord | null>(null);
  const [mapRows, setMapRows] = useState<
    {
      category_name: string;
      expected_uplift_pct: number;
      priority: 'High' | 'Medium';
      is_active: boolean;
    }[]
  >([]);
  const [savingMaps, setSavingMaps] = useState(false);

  // Create festival modal
  const [createOpen, setCreateOpen] = useState(false);
  const [newCode, setNewCode] = useState('');
  const [newName, setNewName] = useState('');
  const [newCategory, setNewCategory] = useState('Cultural & Religious');
  const [newRegion, setNewRegion] = useState('All India');
  const [newLeadDays, setNewLeadDays] = useState('21');
  const [newUplift, setNewUplift] = useState('40');
  const [newDate, setNewDate] = useState('2027-01-14');
  const [savingCreate, setSavingCreate] = useState(false);

  const openEditOccurrence = (fest: FestivalRecord) => {
    const existing = fest.occurrences.find((o) => o.year === selectedYear);
    setEditingDateFest(fest);
    setOccYear(selectedYear);
    setOccDate(existing?.festival_date ?? `${selectedYear}-01-14`);
    setOccStart(existing?.start_date ?? '');
    setOccEnd(existing?.end_date ?? '');
    setOccNotes(existing?.notes ?? '');
    setErrorMsg(null);
  };

  const handleSaveOccurrence = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingDateFest) return;
    setSavingOcc(true);
    setErrorMsg(null);
    try {
      await upsertFestivalOccurrenceApi(editingDateFest.id, occYear, {
        year: occYear,
        festival_date: occDate,
        start_date: occStart || null,
        end_date: occEnd || null,
        notes: occNotes.trim() || undefined,
      });
      setSuccessMsg(
        `Updated ${editingDateFest.name} (${occYear}) calendar date to ${occDate}.`
      );
      setEditingDateFest(null);
      onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to save festival date.');
    } finally {
      setSavingOcc(false);
    }
  };

  const openEditMappings = (fest: FestivalRecord) => {
    setEditingMapFest(fest);
    setMapRows(
      fest.category_mappings.map((m) => ({
        category_name: m.category_name,
        expected_uplift_pct: m.expected_uplift_pct,
        priority: (m.priority === 'Medium' ? 'Medium' : 'High') as 'High' | 'Medium',
        is_active: m.is_active,
      }))
    );
    setErrorMsg(null);
  };

  const handleSaveMappings = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingMapFest) return;
    setSavingMaps(true);
    setErrorMsg(null);
    try {
      await replaceFestivalMappingsApi(
        editingMapFest.id,
        mapRows.filter((r) => r.category_name.trim().length >= 2)
      );
      setSuccessMsg(`Saved category mappings for ${editingMapFest.name}.`);
      setEditingMapFest(null);
      onRefresh();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to update festival mappings.'
      );
    } finally {
      setSavingMaps(false);
    }
  };

  const handleCreateFestival = async (e: FormEvent) => {
    e.preventDefault();
    setSavingCreate(true);
    setErrorMsg(null);
    try {
      const created = await createFestivalApi({
        code: newCode.trim().toUpperCase(),
        name: newName.trim(),
        festival_category: newCategory,
        region: newRegion.trim(),
        alert_lead_days: Number(newLeadDays) || 21,
        default_uplift_pct: Number(newUplift) || 35,
        occurrences: newDate
          ? [
              {
                year: Number(newDate.slice(0, 4)),
                festival_date: newDate,
              },
            ]
          : [],
      });
      setSuccessMsg(`Added festival ${created.name} (${created.code}) to calendar.`);
      setCreateOpen(false);
      setNewCode('');
      setNewName('');
      onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to create festival.');
    } finally {
      setSavingCreate(false);
    }
  };

  const filteredFestivals = festivals.filter(
    (f) =>
      regionFilter === 'All' ||
      f.region.toLowerCase().includes(regionFilter.toLowerCase()) ||
      f.region.toLowerCase() === 'all india'
  );

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Indian Festival Calendar */}
      <section className="rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Indian Retail Festival Calendar (Year-Specific Dates)
            </h2>
            <p className="text-xs text-slate-500">
              Lunar festival dates shift every year — store and review annual dates, regional scope, lead windows, and mapped categories
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select festival year"
              value={selectedYear}
              onChange={(e) => setSelectedYear(Number(e.target.value))}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-800 focus:border-blue-600 focus:outline-none"
            >
              <option value={2025}>Year 2025</option>
              <option value={2026}>Year 2026</option>
              <option value={2027}>Year 2027</option>
            </select>
            <select
              aria-label="Filter festival region"
              value={regionFilter}
              onChange={(e) => setRegionFilter(e.target.value)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="All">All Regions</option>
              <option value="All India">Pan-India</option>
              <option value="West">West / Maharashtra</option>
              <option value="South">South / Kerala</option>
              <option value="North">North</option>
            </select>
            {canManage && (
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-medium text-white hover:bg-blue-700"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Festival
              </button>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] border-collapse text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-4 py-2.5">Festival</th>
                <th className="px-3 py-2.5">Region &amp; Type</th>
                <th className="px-3 py-2.5">{selectedYear} Date &amp; Window</th>
                <th className="px-3 py-2.5 text-right">Lead Window</th>
                <th className="px-3 py-2.5">Mapped Product Categories (Rule Uplift)</th>
                {canManage && <th className="px-4 py-2.5 text-right">Configure</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {filteredFestivals.map((fest) => {
                const occ = fest.occurrences.find((o) => o.year === selectedYear);
                return (
                  <tr key={fest.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{fest.name}</div>
                      <div className="text-[11px] font-mono text-slate-400">{fest.code}</div>
                    </td>
                    <td className="px-3 py-3">
                      <div className="font-medium text-slate-700">{fest.region}</div>
                      <div className="text-[11px] text-slate-500">{fest.festival_category}</div>
                    </td>
                    <td className="px-3 py-3 tabular-nums">
                      {occ ? (
                        <div>
                          <div className="font-semibold text-slate-900">{occ.festival_date}</div>
                          {occ.start_date && occ.end_date && (
                            <div className="text-[11px] text-slate-500">
                              Window: {occ.start_date} → {occ.end_date}
                            </div>
                          )}
                          {occ.notes && (
                            <div className="text-[10px] text-slate-400">{occ.notes}</div>
                          )}
                        </div>
                      ) : (
                        <span className="text-amber-700">Not set for {selectedYear}</span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-slate-700">
                      {fest.alert_lead_days} days prior
                    </td>
                    <td className="px-3 py-3 max-w-[320px]">
                      <div className="flex flex-wrap gap-1">
                        {fest.category_mappings
                          .filter((m) => m.is_active)
                          .slice(0, 5)
                          .map((m) => (
                            <span
                              key={m.id}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] text-slate-700"
                            >
                              {m.category_name}
                              <span className="font-semibold text-blue-700">
                                +{m.expected_uplift_pct}%
                              </span>
                            </span>
                          ))}
                        {fest.category_mappings.filter((m) => m.is_active).length > 5 && (
                          <span className="text-[10px] text-slate-500">
                            +{fest.category_mappings.filter((m) => m.is_active).length - 5} more
                          </span>
                        )}
                      </div>
                    </td>
                    {canManage && (
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openEditOccurrence(fest)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
                          >
                            <Calendar className="h-3 w-3" />
                            Date
                          </button>
                          <button
                            type="button"
                            onClick={() => openEditMappings(fest)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
                          >
                            <Tags className="h-3 w-3" />
                            Categories
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Learned Uplifts from Past Festivals */}
      <section className="rounded-lg border border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Learned Branch Uplifts from Past Festivals (POS Sales Evidence)
          </h2>
          <p className="text-xs text-slate-500">
            Compares pre-festival sales velocity against each branch&apos;s baseline; when sufficient evidence exists, forecasts use learned uplift instead of static rules
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] border-collapse text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-4 py-2.5">Past Festival</th>
                <th className="px-3 py-2.5">Branch</th>
                <th className="px-3 py-2.5">Category</th>
                <th className="px-3 py-2.5 text-right">Baseline Daily</th>
                <th className="px-3 py-2.5 text-right">Pre-Festival Daily</th>
                <th className="px-3 py-2.5 text-right">Observed Uplift</th>
                <th className="px-4 py-2.5 text-right">Evidence Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {learnedUplifts.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-slate-500">
                    No prior festival sales windows available yet; rule-based category mappings will be used and labeled as estimated uplifts.
                  </td>
                </tr>
              ) : (
                learnedUplifts.slice(0, 12).map((u) => (
                  <tr
                    key={`${u.festival_code}-${u.year}-${u.branch_id}-${u.category_name}`}
                    className="hover:bg-slate-50/70"
                  >
                    <td className="px-4 py-2 font-medium text-slate-900">
                      {u.festival_name} ({u.year})
                      <div className="text-[10px] text-slate-400">{u.festival_date}</div>
                    </td>
                    <td className="px-3 py-2 text-slate-700">{u.branch_name}</td>
                    <td className="px-3 py-2 font-medium text-slate-800">{u.category_name}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                      {u.baseline_daily_units}/day
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums font-medium text-slate-900">
                      {u.pre_festival_daily_units}/day
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums font-semibold text-blue-700">
                      +{u.observed_uplift_pct}%
                    </td>
                    <td className="px-4 py-2 text-right">
                      <span
                        className={`inline-block rounded px-2 py-0.5 text-[10px] font-medium ${
                          u.sufficient_evidence
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {u.sufficient_evidence
                          ? `Historical-data (${u.sample_units} units)`
                          : `Low sample (${u.sample_units} units)`}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Edit Year Date Modal */}
      {editingDateFest && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Update {editingDateFest.name} Date ({occYear})
                </h3>
                <p className="text-xs text-slate-500">
                  Store year-specific dates cleanly for lunar/calendar shifts
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingDateFest(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleSaveOccurrence} className="space-y-3.5 p-5 text-xs">
              <div>
                <label className="mb-1 block font-medium text-slate-700">
                  Festival Date *
                </label>
                <input
                  type="date"
                  required
                  value={occDate}
                  onChange={(e) => setOccDate(e.target.value)}
                  className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900 focus:border-blue-600 focus:outline-none"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-medium text-slate-700">
                    Start Date (Optional)
                  </label>
                  <input
                    type="date"
                    value={occStart}
                    onChange={(e) => setOccStart(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900 focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700">
                    End Date (Optional)
                  </label>
                  <input
                    type="date"
                    value={occEnd}
                    onChange={(e) => setOccEnd(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900 focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">Notes</label>
                <input
                  type="text"
                  value={occNotes}
                  onChange={(e) => setOccNotes(e.target.value)}
                  placeholder="e.g., Crescent sighting / regional timing"
                  className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900 focus:border-blue-600 focus:outline-none"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingDateFest(null)}
                  className="h-8 rounded-md border border-slate-200 px-3 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingOcc}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 font-medium text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {savingOcc && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Save Date
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Mappings Modal */}
      {editingMapFest && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Category Mappings · {editingMapFest.name}
                </h3>
                <p className="text-xs text-slate-500">
                  Configure initial business-rule uplifts per category (overridden when historical festival evidence exists)
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingMapFest(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleSaveMappings} className="space-y-3 p-5 text-xs">
              <div className="space-y-2">
                {mapRows.map((row, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-12 items-center gap-2 rounded border border-slate-200 bg-slate-50/50 p-2"
                  >
                    <div className="col-span-5">
                      <input
                        type="text"
                        list="festival-cat-options"
                        value={row.category_name}
                        onChange={(e) =>
                          setMapRows((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, category_name: e.target.value } : r
                            )
                          )
                        }
                        placeholder="Category name"
                        className="h-7 w-full rounded border border-slate-200 bg-white px-2 text-xs text-slate-900"
                      />
                    </div>
                    <div className="col-span-3 flex items-center gap-1">
                      <span className="text-slate-500">+</span>
                      <input
                        type="number"
                        min={0}
                        max={500}
                        value={row.expected_uplift_pct}
                        onChange={(e) =>
                          setMapRows((prev) =>
                            prev.map((r, i) =>
                              i === idx
                                ? { ...r, expected_uplift_pct: Number(e.target.value) }
                                : r
                            )
                          )
                        }
                        className="h-7 w-full rounded border border-slate-200 bg-white px-2 text-xs text-slate-900 tabular-nums"
                      />
                      <span className="text-slate-500">%</span>
                    </div>
                    <div className="col-span-3">
                      <select
                        value={row.priority}
                        onChange={(e) =>
                          setMapRows((prev) =>
                            prev.map((r, i) =>
                              i === idx
                                ? { ...r, priority: e.target.value as 'High' | 'Medium' }
                                : r
                            )
                          )
                        }
                        className="h-7 w-full rounded border border-slate-200 bg-white px-2 text-xs text-slate-900"
                      >
                        <option value="High">High Priority</option>
                        <option value="Medium">Medium Priority</option>
                      </select>
                    </div>
                    <div className="col-span-1 text-right">
                      <button
                        type="button"
                        onClick={() =>
                          setMapRows((prev) => prev.filter((_, i) => i !== idx))
                        }
                        className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        title="Remove category"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <datalist id="festival-cat-options">
                {availableCategories.map((cat) => (
                  <option key={cat} value={cat} />
                ))}
              </datalist>

              <div className="flex items-center justify-between pt-2">
                <button
                  type="button"
                  onClick={() =>
                    setMapRows((prev) => [
                      ...prev,
                      {
                        category_name: availableCategories[0] ?? 'Sweets',
                        expected_uplift_pct: 40,
                        priority: 'High',
                        is_active: true,
                      },
                    ])
                  }
                  className="inline-flex h-8 items-center gap-1 rounded border border-slate-200 px-2.5 font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Category Row
                </button>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setEditingMapFest(null)}
                    className="h-8 rounded-md border border-slate-200 px-3 font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={savingMaps}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 font-medium text-white hover:bg-blue-700 disabled:opacity-60"
                  >
                    {savingMaps && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    Save Mappings
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create Festival Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <h3 className="text-sm font-semibold text-slate-900">Add Festival Event</h3>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleCreateFestival} className="space-y-3 p-5 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Code *</label>
                  <input
                    type="text"
                    required
                    value={newCode}
                    onChange={(e) => setNewCode(e.target.value)}
                    placeholder="e.g. BAISAKHI"
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Name *</label>
                  <input
                    type="text"
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="e.g. Baisakhi"
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Region *</label>
                  <input
                    type="text"
                    required
                    value={newRegion}
                    onChange={(e) => setNewRegion(e.target.value)}
                    placeholder="All India / North / South"
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Type</label>
                  <input
                    type="text"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Date *</label>
                  <input
                    type="date"
                    required
                    value={newDate}
                    onChange={(e) => setNewDate(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2 text-slate-900"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Lead Days</label>
                  <input
                    type="number"
                    min={1}
                    max={120}
                    value={newLeadDays}
                    onChange={(e) => setNewLeadDays(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700">Uplift %</label>
                  <input
                    type="number"
                    min={0}
                    max={500}
                    value={newUplift}
                    onChange={(e) => setNewUplift(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-slate-900"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="h-8 rounded-md border border-slate-200 px-3 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingCreate}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 font-medium text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {savingCreate && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Create Festival
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
