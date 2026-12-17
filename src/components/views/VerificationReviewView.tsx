import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Clock,
  FileText,
  FileWarning,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  fetchVerificationQueueApi,
  reviewBranchVerificationApi,
  reviewBusinessVerificationApi,
} from '../../services/api';
import {
  BusinessVerificationRecord,
  VerificationDocRecord,
  VerificationStatus,
} from '../../types/verification';
import { ProtectedImage } from '../common/ProtectedImage';

function renderDocArtifact(doc: VerificationDocRecord, heightClass: string) {
  if (doc.mime_type === 'application/pdf') {
    return (
      <div className={`flex ${heightClass} flex-col items-center justify-center bg-[#F5F6FC] text-[#6655E8]`}>
        <FileText className="h-7 w-7" />
        <span className="mt-1 text-[11px] font-semibold">PDF Uploaded</span>
      </div>
    );
  }
  return (
    <div className={`${heightClass} bg-[#F5F6FC]`}>
      <ProtectedImage
        src={`/api/verification/documents/${doc.id}/file`}
        alt={doc.file_name}
        className="h-full w-full object-cover"
        placeholderLabel={doc.doc_type.replace(/_/g, ' ')}
      />
    </div>
  );
}

export function VerificationReviewView() {
  const [queue, setQueue] = useState<BusinessVerificationRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState<'All' | VerificationStatus>('All');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [notesByBusiness, setNotesByBusiness] = useState<Record<number, string>>({});
  const [notesByBranch, setNotesByBranch] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [acting, setActing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const loadQueue = async (filter: 'All' | VerificationStatus = statusFilter) => {
    setLoading(true);
    setError(null);
    try {
      const items = await fetchVerificationQueueApi(filter);
      setQueue(items);
      if (items.length > 0 && !items.some((i) => i.id === selectedId)) {
        setSelectedId(items[0].id);
      } else if (items.length === 0) {
        setSelectedId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load verification queue');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadQueue(statusFilter);
  }, [statusFilter]);

  const selectedRecord = queue.find((item) => item.id === selectedId) || null;

  const updateRecordInQueue = (updated: BusinessVerificationRecord) => {
    setQueue((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    setSelectedId(updated.id);
  };

  const handleReviewBusiness = async (
    businessId: number,
    decision: 'Approved' | 'Rejected' | 'Resubmission required'
  ) => {
    setActing(true);
    setError(null);
    setToast(null);
    try {
      const updated = await reviewBusinessVerificationApi(
        businessId,
        decision,
        notesByBusiness[businessId]?.trim() || undefined
      );
      updateRecordInQueue(updated);
      setToast(`Workspace marked as ${decision}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Review action failed');
    } finally {
      setActing(false);
    }
  };

  const handleReviewBranch = async (
    branchId: string,
    decision: 'Approved' | 'Rejected' | 'Resubmission required'
  ) => {
    setActing(true);
    setError(null);
    setToast(null);
    try {
      const updated = await reviewBranchVerificationApi(
        branchId,
        decision,
        notesByBranch[branchId]?.trim() || undefined
      );
      updateRecordInQueue(updated);
      setToast(`Branch verification updated to ${decision}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Branch review action failed');
    } finally {
      setActing(false);
    }
  };

  const statusPill = (status: string) => {
    switch (status) {
      case 'Approved':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'Resubmission required':
        return 'bg-[#6655E8]/10 text-[#6655E8] border-[#6655E8]/30';
      case 'Rejected':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-amber-50 text-amber-700 border-amber-200';
    }
  };

  return (
    <div className="space-y-6">
      {/* Header + Filter Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[#6655E8]" />
            <h1 className="text-[18px] font-semibold tracking-tight text-[#0B1020]">
              Workspace & Branch Verification Queue
            </h1>
          </div>
          <p className="mt-0.5 text-[12px] text-[#7C849E]">
            Inspect uploaded business proof documents, optional branch photos, integrity flags, and submitted branch details to approve genuine retailers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(['All', 'Pending', 'Resubmission required', 'Approved', 'Rejected'] as const).map(
            (filterKey) => (
              <button
                key={filterKey}
                type="button"
                onClick={() => setStatusFilter(filterKey)}
                className={`rounded-xl px-3 py-1.5 text-[12px] font-medium transition-colors ${
                  statusFilter === filterKey
                    ? 'bg-[#6655E8] text-white shadow-[0_4px_14px_rgba(102,85,232,0.4)]'
                    : 'border border-[#E4E7F2] bg-[#F5F6FC] text-[#0B1020] hover:border-[#A99BFF]'
                }`}
              >
                {filterKey}
              </button>
            )
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-[12px] text-rose-700">
          {error}
        </div>
      )}
      {toast && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-[12px] text-emerald-700">
          {toast}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Left Submission List */}
        <div className="xl:col-span-4 space-y-3">
          {loading ? (
            <div className="h-48 animate-pulse rounded-2xl border border-[#E4E7F2] bg-white" />
          ) : queue.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[#D8DCF0] bg-white p-8 text-center">
              <Clock className="mx-auto h-7 w-7 text-[#7C849E]" />
              <div className="mt-2 text-[13px] font-semibold text-[#0B1020]">
                No submissions match filter
              </div>
            </div>
          ) : (
            queue.map((item) => {
              const active = item.id === selectedId;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedId(item.id)}
                  className={`w-full rounded-2xl border p-4 text-left transition-all ${
                    active
                      ? 'border-[#6655E8] bg-white ring-2 ring-[#6655E8]/20 shadow-md'
                      : 'border-[#E4E7F2] bg-white hover:border-[#A99BFF]'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-[14px] font-semibold text-[#0B1020]">
                        {item.business_name}
                      </div>
                      <div className="truncate text-[12px] text-[#7C849E]">
                        Owner: {item.owner_name || item.owner_email}
                      </div>
                    </div>
                    <span
                      className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold ${statusPill(
                        item.verification_status
                      )}`}
                    >
                      {item.verification_status}
                    </span>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#7C849E]">
                    <span>{item.branches.length} branch(es)</span>
                    {item.suspicious_count > 0 ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2 py-0.5 font-semibold text-amber-700">
                        <FileWarning className="h-3 w-3" />
                        {item.suspicious_count} integrity flag
                        {item.suspicious_count === 1 ? '' : 's'}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                        <Sparkles className="h-3 w-3" />
                        No image hash flags
                      </span>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Right Detailed Review Desk */}
        <div className="xl:col-span-8">
          {!selectedRecord ? (
            <div className="rounded-2xl border border-[#E4E7F2] bg-white p-12 text-center text-[13px] text-[#7C849E]">
              Select a workspace submission from the queue to inspect proof artifacts and take action.
            </div>
          ) : (
            <div className="space-y-6">
              {/* Business Summary & Workspace Decision */}
              <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#ECEEF6] pb-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[18px] font-semibold text-[#0B1020]">
                        {selectedRecord.business_name}
                      </h2>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusPill(
                          selectedRecord.verification_status
                        )}`}
                      >
                        {selectedRecord.verification_status}
                      </span>
                    </div>
                    <p className="mt-1 text-[12px] text-[#7C849E]">
                      Reg: {selectedRecord.registration_number} · Category: {selectedRecord.business_category} · Code:{' '}
                      <span className="font-mono font-semibold text-[#6655E8]">
                        {selectedRecord.challenge_code}
                      </span>
                    </p>
                    <p className="mt-0.5 text-[12px] text-[#7C849E]">
                      {selectedRecord.registered_address} · {selectedRecord.contact_phone} · {selectedRecord.contact_email}
                    </p>
                  </div>
                </div>

                {/* Reviewer Decision Controls */}
                <div className="space-y-3">
                  <label className="block text-[12px] font-semibold text-[#0B1020]">
                    Workspace Review Notes
                  </label>
                  <textarea
                    rows={2}
                    value={notesByBusiness[selectedRecord.id] ?? selectedRecord.reviewer_notes ?? ''}
                    onChange={(e) =>
                      setNotesByBusiness((prev) => ({
                        ...prev,
                        [selectedRecord.id]: e.target.value,
                      }))
                    }
                    placeholder="Record reason for approval, rejection, or required resubmission..."
                    className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
                  />
                  <div className="flex flex-wrap gap-2.5">
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleReviewBusiness(selectedRecord.id, 'Approved')}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-4 py-2 text-[12px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      Approve Workspace
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() =>
                        handleReviewBusiness(selectedRecord.id, 'Resubmission required')
                      }
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[#6655E8]/40 bg-[#F5F6FC] px-4 py-2 text-[12px] font-semibold text-[#6655E8] hover:bg-[#6655E8]/10 disabled:opacity-60"
                    >
                      <RefreshCw className="h-4 w-4" />
                      Request Resubmission
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleReviewBusiness(selectedRecord.id, 'Rejected')}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-[12px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                    >
                      <XCircle className="h-4 w-4" />
                      Reject Workspace
                    </button>
                  </div>
                </div>
              </div>

              {/* Business Proof Documents */}
              <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6">
                <h3 className="mb-3 text-[14px] font-semibold text-[#0B1020]">
                  Business Registration & Supporting Proof
                </h3>
                {selectedRecord.business_documents.length === 0 ? (
                  <p className="text-[12px] text-[#7C849E]">
                    No business-level files uploaded (e.g. seeded workspace).
                  </p>
                ) : (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {selectedRecord.business_documents.map((doc) => (
                      <div
                        key={doc.id}
                        className="overflow-hidden rounded-2xl border border-[#E4E7F2] bg-[#FAFBFD]"
                      >
                        {renderDocArtifact(doc, 'h-44')}
                        <div className="p-3.5 space-y-2">
                          <div className="flex items-center justify-between text-[12px]">
                            <span className="font-semibold text-[#0B1020] truncate">
                              {doc.file_name}
                            </span>
                            <span className="font-mono text-[10px] text-[#7C849E]">
                              sha:{doc.sha256_hash.slice(0, 10)}
                            </span>
                          </div>
                          <div className="text-[11px] text-[#7C849E]">
                            {doc.image_width && doc.image_height
                              ? `${doc.image_width}×${doc.image_height}px · `
                              : ''}
                            Quality: {doc.quality_status} · Duplicate: {doc.duplicate_status}
                          </div>
                          {doc.ai_check_summary && (
                            <div className="rounded-lg bg-white border border-[#ECEEF6] px-2.5 py-1.5 text-[11px] text-[#0B1020]">
                              <span className="font-semibold text-[#6655E8]">
                                Demo AI Heuristic:
                              </span>{' '}
                              {doc.ai_check_summary}
                            </div>
                          )}
                          {doc.suspicious_flags.map((flag, i) => (
                            <div
                              key={i}
                              className="flex items-start gap-1.5 rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-[11px] text-amber-800"
                            >
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                              <span>{flag}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Branches Verification */}
              <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6 space-y-5">
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-[#6655E8]" />
                  <h3 className="text-[14px] font-semibold text-[#0B1020]">
                    Branch Locations &amp; Details Verification
                  </h3>
                </div>

                {selectedRecord.branches.map((branch) => (
                  <div
                    key={branch.id}
                    className="rounded-2xl border border-[#E4E7F2] bg-[#FAFBFD] p-4 space-y-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <h4 className="text-[14px] font-semibold text-[#0B1020]">
                            {branch.name}
                          </h4>
                          <span className="font-mono text-[11px] text-[#7C849E]">
                            {branch.code}
                          </span>
                          <span
                            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold ${statusPill(
                              branch.verification_status
                            )}`}
                          >
                            {branch.verification_status}
                          </span>
                        </div>
                        <p className="text-[12px] text-[#7C849E]">
                          {branch.city} · {branch.street_address || branch.region}
                        </p>
                      </div>
                    </div>

                    {branch.documents.length > 0 ? (
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                        {branch.documents.map((doc) => (
                          <div
                            key={doc.id}
                            className="overflow-hidden rounded-xl border border-[#E4E7F2] bg-white"
                          >
                            {renderDocArtifact(doc, 'h-36')}
                            <div className="p-3 space-y-1.5">
                              <div className="text-[11px] font-semibold text-[#0B1020]">
                                {doc.doc_type.replace(/_/g, ' ')}
                              </div>
                              <div className="text-[10px] text-[#7C849E]">
                                {doc.image_width && doc.image_height
                                  ? `${doc.image_width}×${doc.image_height}px · `
                                  : ''}
                                {doc.duplicate_status}
                              </div>
                              {doc.ai_check_summary && (
                                <div className="text-[10px] text-[#0B1020]">
                                  {doc.ai_check_summary}
                                </div>
                              )}
                              {doc.suspicious_flags.map((flag, idx) => (
                                <div
                                  key={idx}
                                  className="flex items-start gap-1 rounded bg-rose-50 border border-rose-200 px-2 py-1 text-[10px] font-medium text-rose-700"
                                >
                                  <ShieldAlert className="h-3 w-3 shrink-0 mt-0.5" />
                                  <span>{flag}</span>
                                </div>
                              ))}
                              {doc.duplicate_matches.map((dm, idx) => (
                                <div
                                  key={idx}
                                  className="rounded bg-amber-50 px-2 py-1 text-[10px] text-amber-800"
                                >
                                  {dm}
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="rounded-xl border border-[#E4E7F2] bg-white px-3.5 py-2.5 text-[11px] text-[#7C849E]">
                        <span className="font-semibold text-[#0B1020]">Submitted Location:</span>{' '}
                        {branch.city} · Region: {branch.region} · Address:{' '}
                        {branch.street_address || 'On file'}
                      </div>
                    )}

                    {/* Branch-level decision controls */}
                    <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[#E4E7F2]">
                      <input
                        type="text"
                        value={notesByBranch[branch.id] ?? branch.verification_notes ?? ''}
                        onChange={(e) =>
                          setNotesByBranch((prev) => ({
                            ...prev,
                            [branch.id]: e.target.value,
                          }))
                        }
                        placeholder="Optional branch verification note"
                        className="flex-1 min-w-[200px] rounded-xl border border-[#DCE1F0] bg-white px-3 py-1.5 text-[12px] text-[#0B1020]"
                      />
                      <button
                        type="button"
                        disabled={acting}
                        onClick={() => handleReviewBranch(branch.id, 'Approved')}
                        className="rounded-xl bg-[#6655E8] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
                      >
                        Approve Branch
                      </button>
                      <button
                        type="button"
                        disabled={acting}
                        onClick={() =>
                          handleReviewBranch(branch.id, 'Resubmission required')
                        }
                        className="rounded-xl border border-[#6655E8]/40 bg-white px-3 py-1.5 text-[11px] font-semibold text-[#6655E8] hover:bg-[#F5F6FC] disabled:opacity-60"
                      >
                        Request Resubmission
                      </button>
                      <button
                        type="button"
                        disabled={acting}
                        onClick={() => handleReviewBranch(branch.id, 'Rejected')}
                        className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
