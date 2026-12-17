import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BadgeCheck,
  Building2,
  Camera,
  CheckCircle2,
  Clock,
  FileText,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Upload,
  XCircle,
} from 'lucide-react';
import {
  fetchMyWorkspaceVerificationApi,
  resubmitWorkspaceDocsApi,
  submitAdditionalBranchApi,
} from '../../services/api';
import {
  BusinessVerificationRecord,
  DocumentUploadPayload,
  VerificationDocRecord,
  VerificationStatus,
} from '../../types/verification';
import { prepareDocumentUpload } from '../../utils/imageUpload';
import { ProtectedImage } from '../common/ProtectedImage';

interface VerificationOnboardingViewProps {
  onWorkspaceUpdated?: () => void;
}

const STATUS_BADGES: Record<
  VerificationStatus,
  { label: string; badgeClass: string; icon: typeof Clock }
> = {
  Pending: {
    label: 'Pending Verification',
    badgeClass: 'bg-amber-50 text-amber-700 border-amber-200',
    icon: Clock,
  },
  Approved: {
    label: 'Approved & Active',
    badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    icon: CheckCircle2,
  },
  'Resubmission required': {
    label: 'Resubmission Required',
    badgeClass: 'bg-[#6655E8]/10 text-[#6655E8] border-[#6655E8]/30',
    icon: RefreshCw,
  },
  Rejected: {
    label: 'Rejected',
    badgeClass: 'bg-rose-50 text-rose-700 border-rose-200',
    icon: XCircle,
  },
};

function renderDocPreview(doc: VerificationDocRecord) {
  if (doc.mime_type === 'application/pdf') {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center bg-[#F5F6FC] text-[#6655E8]">
        <FileText className="h-7 w-7" />
        <span className="mt-1 text-[11px] font-semibold">PDF Document</span>
      </div>
    );
  }
  return (
    <ProtectedImage
      src={`/api/verification/documents/${doc.id}/file`}
      alt={doc.file_name}
      className="h-full w-full object-cover"
      placeholderLabel={doc.doc_type.replace(/_/g, ' ')}
    />
  );
}

export function VerificationOnboardingView({
  onWorkspaceUpdated,
}: VerificationOnboardingViewProps) {
  const [record, setRecord] = useState<BusinessVerificationRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Resubmission state
  const [businessRegDoc, setBusinessRegDoc] = useState<DocumentUploadPayload | null>(null);
  const [selectedResubmitBranchId, setSelectedResubmitBranchId] = useState<string>('');
  const [resubmitStorefront, setResubmitStorefront] = useState<DocumentUploadPayload | null>(null);
  const [resubmitInterior, setResubmitInterior] = useState<DocumentUploadPayload | null>(null);
  const [resubmitAddressProof, setResubmitAddressProof] = useState<DocumentUploadPayload | null>(
    null
  );
  const [resubmitChallengeConfirmed, setResubmitChallengeConfirmed] = useState(false);

  // Additional Branch state (when Approved)
  const [showAddBranchForm, setShowAddBranchForm] = useState(false);
  const [newBranchCode, setNewBranchCode] = useState('');
  const [newBranchName, setNewBranchName] = useState('');
  const [newBranchArea, setNewBranchArea] = useState('');
  const [newBranchPinCode, setNewBranchPinCode] = useState('');
  const [newBranchCity, setNewBranchCity] = useState('');
  const [newBranchState, setNewBranchState] = useState('');
  const [newBranchRegion, setNewBranchRegion] = useState('West');
  const [newBranchAddress, setNewBranchAddress] = useState('');
  const [newBranchTarget, setNewBranchTarget] = useState('2500000');
  const [newStorefront, setNewStorefront] = useState<DocumentUploadPayload | null>(null);
  const [newInterior, setNewInterior] = useState<DocumentUploadPayload | null>(null);
  const [newAddressProof, setNewAddressProof] = useState<DocumentUploadPayload | null>(null);
  const [newBranchChallengeConfirmed, setNewBranchChallengeConfirmed] = useState(false);

  const loadVerification = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchMyWorkspaceVerificationApi();
      setRecord(data);
      if (data.branches.length > 0 && !selectedResubmitBranchId) {
        setSelectedResubmitBranchId(data.branches[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load workspace verification');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadVerification();
  }, []);

  const handleFilePick = async (
    file: File | undefined,
    docType: DocumentUploadPayload['doc_type'],
    confirmed: boolean,
    setter: (doc: DocumentUploadPayload | null) => void
  ) => {
    if (!file) return;
    setError(null);
    try {
      const payload = await prepareDocumentUpload(file, docType, confirmed);
      setter(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to process image file');
    }
  };

  const handleResubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!record) return;
    setError(null);
    setActionMessage(null);

    if (
      !businessRegDoc &&
      !resubmitStorefront &&
      !resubmitInterior &&
      !resubmitAddressProof
    ) {
      setError('Please upload at least one updated business proof or optional branch document to resubmit.');
      return;
    }

    setSubmitting(true);
    try {
      const hasBranchDoc = Boolean(
        resubmitStorefront || resubmitInterior || resubmitAddressProof
      );
      const updated = await resubmitWorkspaceDocsApi({
        ...(resubmitStorefront ? { challenge_code: record.challenge_code } : {}),
        ...(businessRegDoc ? { business_proof: businessRegDoc } : {}),
        ...(hasBranchDoc && selectedResubmitBranchId
          ? { branch_id: selectedResubmitBranchId }
          : {}),
        ...(resubmitStorefront
          ? {
              storefront_photo: {
                ...resubmitStorefront,
                challenge_code_confirmed: resubmitChallengeConfirmed,
              },
            }
          : {}),
        ...(resubmitInterior ? { interior_photo: resubmitInterior } : {}),
        ...(resubmitAddressProof ? { address_proof: resubmitAddressProof } : {}),
      });
      setRecord(updated);
      setBusinessRegDoc(null);
      setResubmitStorefront(null);
      setResubmitInterior(null);
      setResubmitAddressProof(null);
      setResubmitChallengeConfirmed(false);
      setActionMessage('Updated verification documents submitted for review.');
      onWorkspaceUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Resubmission failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAddAdditionalBranch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!record) return;
    setError(null);
    setActionMessage(null);

    const derivedCode =
      newBranchCode.trim() ||
      `BR-${newBranchCity.trim().slice(0, 3).toUpperCase() || 'NEW'}-${
        record.branches.length + 1
      }`;

    if (
      !newBranchName.trim() ||
      !newBranchArea.trim() ||
      !newBranchPinCode.trim() ||
      !newBranchCity.trim() ||
      !newBranchState.trim() ||
      !newBranchAddress.trim()
    ) {
      setError(
        'Branch name, area/locality, PIN code, city, state, and complete street address are required.'
      );
      return;
    }
    if (!/^[A-Za-z0-9 -]{4,12}$/.test(newBranchPinCode.trim())) {
      setError('Enter a valid PIN / postal code.');
      return;
    }

    const area = newBranchArea.trim();
    const city = newBranchCity.trim();
    const state = newBranchState.trim();
    const pin = newBranchPinCode.trim();
    const baseAddress = newBranchAddress.trim();
    const formattedCity =
      area && !city.toLowerCase().includes(area.toLowerCase()) ? `${area}, ${city}` : city;
    const lowerAddr = baseAddress.toLowerCase();
    const extraParts = [area, city, state, pin].filter(
      (part) => Boolean(part) && !lowerAddr.includes(part.toLowerCase())
    );
    const formattedAddress =
      extraParts.length > 0 ? `${baseAddress}, ${extraParts.join(', ')}` : baseAddress;

    setSubmitting(true);
    try {
      const updated = await submitAdditionalBranchApi({
        code: derivedCode,
        name: newBranchName.trim(),
        city: formattedCity.slice(0, 120),
        region: newBranchRegion.trim() || 'West',
        street_address: formattedAddress.slice(0, 400),
        monthly_target: Number(newBranchTarget) || 2500000,
        ...(newStorefront ? { challenge_code: record.challenge_code } : {}),
        ...(newStorefront
          ? {
              storefront_photo: {
                ...newStorefront,
                challenge_code_confirmed: newBranchChallengeConfirmed,
              },
            }
          : {}),
        ...(newInterior ? { interior_photo: newInterior } : {}),
        ...(newAddressProof ? { address_proof: newAddressProof } : {}),
      });
      setRecord(updated);
      setShowAddBranchForm(false);
      setNewBranchCode('');
      setNewBranchName('');
      setNewBranchArea('');
      setNewBranchPinCode('');
      setNewBranchCity('');
      setNewBranchState('');
      setNewBranchAddress('');
      setNewStorefront(null);
      setNewInterior(null);
      setNewAddressProof(null);
      setNewBranchChallengeConfirmed(false);
      setActionMessage(
        'New branch submitted for verification. Once approved, it will join active rankings and inventory.'
      );
      onWorkspaceUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit branch for verification');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-32 animate-pulse rounded-2xl border border-[#E4E7F2] bg-white" />
        <div className="h-64 animate-pulse rounded-2xl border border-[#E4E7F2] bg-white" />
      </div>
    );
  }

  if (!record) {
    return (
      <div className="rounded-2xl border border-[#E4E7F2] bg-white p-8 text-center">
        <ShieldAlert className="mx-auto h-9 w-9 text-[#6655E8]" />
        <h2 className="mt-3 text-[16px] font-semibold text-[#0B1020]">
          Workspace Verification Record Unavailable
        </h2>
        <p className="mt-1 text-[13px] text-[#7C849E]">
          {error || 'No verification submission was found for your workspace.'}
        </p>
      </div>
    );
  }

  const statusMeta =
    STATUS_BADGES[record.verification_status as VerificationStatus] || STATUS_BADGES.Pending;
  const StatusIcon = statusMeta.icon;
  const isApproved = record.verification_status === 'Approved';

  return (
    <div className="space-y-6">
      {/* Status Banner */}
      <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6 shadow-[0_10px_30px_-18px_rgba(11,16,32,0.14)]">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#0B1020] px-3 py-1 text-[11px] font-semibold text-[#A99BFF]">
                <Sparkles className="h-3 w-3" />
                STOCKLY Workspace Verification
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${statusMeta.badgeClass}`}
              >
                <StatusIcon className="h-3.5 w-3.5" />
                {statusMeta.label}
              </span>
            </div>
            <h1 className="text-[20px] font-semibold tracking-tight text-[#0B1020]">
              {record.business_name}
            </h1>
            <p className="text-[13px] text-[#7C849E]">
              Reg. {record.registration_number} · {record.business_category} · {record.registered_address}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="rounded-xl border border-[#E4E7F2] bg-[#F5F6FC] px-3.5 py-2 text-right">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Fresh-Photo Code (Optional)
              </div>
              <div className="font-mono text-[14px] font-bold text-[#6655E8]">
                {record.challenge_code}
              </div>
            </div>
            {isApproved && (
              <button
                type="button"
                onClick={() => setShowAddBranchForm((v) => !v)}
                className="inline-flex items-center gap-2 rounded-xl bg-[#6655E8] px-4 py-2.5 text-[13px] font-semibold text-white hover:bg-[#5746DB] shadow-[0_6px_20px_-6px_rgba(102,85,232,0.6)] transition-colors"
              >
                <Plus className="h-4 w-4" />
                <span>{showAddBranchForm ? 'Close Branch Form' : 'Submit New Branch'}</span>
              </button>
            )}
          </div>
        </div>

        {!isApproved && (
          <div className="mt-4 rounded-xl border border-[#A99BFF]/40 bg-[#F5F6FC] px-4 py-3 text-[12px] text-[#0B1020]">
            Your workspace remains in verification onboarding until an authorized reviewer approves your business registration proof and submitted branch details. POS, analytics, inventory, and team invites unlock automatically upon approval.
          </div>
        )}

        {record.reviewer_notes && (
          <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12px] text-amber-900">
            <span className="font-semibold">Reviewer Note: </span>
            {record.reviewer_notes}
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-[12px] text-rose-700">
            {error}
          </div>
        )}
        {actionMessage && (
          <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-[12px] text-emerald-700">
            {actionMessage}
          </div>
        )}
      </div>

      {/* Add Additional Branch Form (Approved Workspaces) */}
      {isApproved && showAddBranchForm && (
        <form
          onSubmit={handleAddAdditionalBranch}
          className="rounded-2xl border border-[#6655E8]/30 bg-white p-6 shadow-[0_12px_32px_-18px_rgba(102,85,232,0.3)] space-y-5"
        >
          <div className="flex items-center justify-between border-b border-[#ECEEF6] pb-3">
            <div>
              <h2 className="text-[15px] font-semibold text-[#0B1020]">
                Submit Additional Branch for Verification
              </h2>
              <p className="text-[12px] text-[#7C849E]">
                Provide branch code, name, locality, PIN code, city, state, region, and complete address details for reviewer approval.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                Branch Code
              </label>
              <input
                type="text"
                value={newBranchCode}
                onChange={(e) => setNewBranchCode(e.target.value)}
                placeholder="Auto e.g. BR-PUN-5"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] font-mono text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                Branch Name *
              </label>
              <input
                type="text"
                value={newBranchName}
                onChange={(e) => setNewBranchName(e.target.value)}
                placeholder="e.g. Pune High Street"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                Area / Locality *
              </label>
              <input
                type="text"
                value={newBranchArea}
                onChange={(e) => setNewBranchArea(e.target.value)}
                placeholder="e.g. Koregaon Park"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                PIN Code *
              </label>
              <input
                type="text"
                value={newBranchPinCode}
                onChange={(e) => setNewBranchPinCode(e.target.value)}
                placeholder="e.g. 411001"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] font-mono text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                City *
              </label>
              <input
                type="text"
                value={newBranchCity}
                onChange={(e) => setNewBranchCity(e.target.value)}
                placeholder="e.g. Pune"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                State *
              </label>
              <input
                type="text"
                value={newBranchState}
                onChange={(e) => setNewBranchState(e.target.value)}
                placeholder="e.g. Maharashtra"
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                Region
              </label>
              <select
                value={newBranchRegion}
                onChange={(e) => setNewBranchRegion(e.target.value)}
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              >
                <option value="West">West</option>
                <option value="South">South</option>
                <option value="North">North</option>
                <option value="East">East</option>
              </select>
            </div>
            <div>
              <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
                Monthly Quota Target
              </label>
              <input
                type="number"
                value={newBranchTarget}
                onChange={(e) => setNewBranchTarget(e.target.value)}
                min={0}
                className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
              Complete Street Address *
            </label>
            <input
              type="text"
              value={newBranchAddress}
              onChange={(e) => setNewBranchAddress(e.target.value)}
              placeholder="Plot / Shop number, street, landmark"
              className="w-full rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3.5 py-2 text-[13px] text-[#0B1020] focus:border-[#6655E8] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[
              {
                label: 'Storefront Photo (Optional)',
                state: newStorefront,
                type: 'branch_storefront' as const,
                setter: setNewStorefront,
              },
              {
                label: 'Interior Photo (Optional)',
                state: newInterior,
                type: 'branch_interior' as const,
                setter: setNewInterior,
              },
              {
                label: 'Branch Address Proof (Optional)',
                state: newAddressProof,
                type: 'branch_address_proof' as const,
                setter: setNewAddressProof,
              },
            ].map((slot) => (
              <div
                key={slot.type}
                className="flex flex-col justify-between rounded-2xl border border-dashed border-[#C7CEE6] bg-[#F5F6FC] p-4 hover:border-[#6655E8] transition-colors"
              >
                <label className="flex cursor-pointer flex-col">
                  <div className="flex items-center gap-2 text-[12px] font-semibold text-[#0B1020]">
                    <Camera className="h-4 w-4 text-[#6655E8]" />
                    <span>{slot.label}</span>
                  </div>
                  <div className="mt-2 text-[11px] text-[#7C849E] truncate">
                    {slot.state
                      ? `${slot.state.file_name} attached`
                      : 'Optional PNG / JPG / WebP'}
                  </div>
                  <input
                    type="file"
                    accept="image/*,application/pdf"
                    className="hidden"
                    onChange={(e) =>
                      void handleFilePick(
                        e.target.files?.[0],
                        slot.type,
                        slot.type === 'branch_storefront' ? newBranchChallengeConfirmed : false,
                        slot.setter
                      )
                    }
                  />
                </label>
                {slot.state && (
                  <button
                    type="button"
                    onClick={() => {
                      slot.setter(null);
                      if (slot.type === 'branch_storefront') {
                        setNewBranchChallengeConfirmed(false);
                      }
                    }}
                    className="mt-2 self-start text-[11px] font-medium text-rose-600 hover:underline"
                  >
                    Remove file
                  </button>
                )}
              </div>
            ))}
          </div>

          {newStorefront && (
            <label className="flex items-start gap-2.5 rounded-xl border border-[#E4E7F2] bg-[#F5F6FC] px-4 py-3 text-[12px] text-[#0B1020]">
              <input
                type="checkbox"
                checked={newBranchChallengeConfirmed}
                onChange={(e) => setNewBranchChallengeConfirmed(e.target.checked)}
                className="mt-0.5 rounded border-[#C7CEE6] text-[#6655E8] focus:ring-[#6655E8]"
              />
              <span>
                <strong>Optional Fresh-Photo Confirmation:</strong> I confirm this storefront photo includes verification code{' '}
                <span className="font-mono font-semibold text-[#6655E8]">
                  {record.challenge_code}
                </span>
                .
              </span>
            </label>
          )}

          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setShowAddBranchForm(false)}
              className="rounded-xl border border-[#DCE1F0] px-4 py-2 text-[13px] font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-xl bg-[#6655E8] px-5 py-2 text-[13px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
            >
              {submitting ? 'Submitting...' : 'Submit Branch for Verification'}
            </button>
          </div>
        </form>
      )}

      {/* Business Documents */}
      <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6">
        <div className="mb-4 flex items-center gap-2">
          <FileText className="h-4 w-4 text-[#6655E8]" />
          <h2 className="text-[15px] font-semibold text-[#0B1020]">
            Submitted Business Proof Documents
          </h2>
        </div>

        {record.business_documents.length === 0 ? (
          <p className="text-[12px] text-[#7C849E]">
            Business registration verified on workspace record.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {record.business_documents.map((doc) => (
              <div
                key={doc.id}
                className="overflow-hidden rounded-2xl border border-[#E4E7F2] bg-[#FAFBFD]"
              >
                <div className="h-40 w-full bg-[#F5F6FC]">{renderDocPreview(doc)}</div>
                <div className="p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-[12px] font-semibold text-[#0B1020]">
                      {doc.file_name}
                    </span>
                    <span className="rounded-full bg-[#6655E8]/10 px-2 py-0.5 text-[10px] font-semibold text-[#6655E8]">
                      {doc.doc_type.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <div className="text-[11px] text-[#7C849E]">
                    {doc.image_width && doc.image_height
                      ? `${doc.image_width}×${doc.image_height}px · `
                      : ''}
                    {(doc.file_size_bytes / 1024).toFixed(1)} KB
                  </div>
                  {doc.ai_check_summary && (
                    <div className="rounded-lg bg-white border border-[#ECEEF6] px-2.5 py-1.5 text-[11px] text-[#0B1020]">
                      <span className="font-semibold text-[#6655E8]">Demo verification:</span>{' '}
                      {doc.ai_check_summary}
                    </div>
                  )}
                  {doc.suspicious_flags.length > 0 && (
                    <div className="space-y-1">
                      {doc.suspicious_flags.map((flag, idx) => (
                        <div
                          key={idx}
                          className="flex items-start gap-1.5 rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-[11px] text-amber-800"
                        >
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                          <span>{flag}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Branches Verification List */}
      <div className="rounded-2xl border border-[#E4E7F2] bg-white p-6">
        <div className="mb-4 flex items-center gap-2">
          <Building2 className="h-4 w-4 text-[#6655E8]" />
          <h2 className="text-[15px] font-semibold text-[#0B1020]">
            Branch Verification Records ({record.branches.length})
          </h2>
        </div>

        <div className="space-y-5">
          {record.branches.map((branch) => {
            const bStatus =
              STATUS_BADGES[branch.verification_status as VerificationStatus] ||
              STATUS_BADGES.Pending;
            const BIcon = bStatus.icon;
            return (
              <div
                key={branch.id}
                className="rounded-2xl border border-[#E4E7F2] bg-[#FAFBFD] p-4 space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-[14px] font-semibold text-[#0B1020]">
                        {branch.name}
                      </h3>
                      <span className="font-mono text-[11px] text-[#7C849E]">
                        {branch.code}
                      </span>
                    </div>
                    <p className="text-[12px] text-[#7C849E]">
                      {branch.city} · {branch.street_address || branch.region}
                    </p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${bStatus.badgeClass}`}
                  >
                    <BIcon className="h-3.5 w-3.5" />
                    {bStatus.label}
                  </span>
                </div>

                {branch.verification_notes && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-900">
                    Note: {branch.verification_notes}
                  </div>
                )}

                {branch.documents.length > 0 && (
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                    {branch.documents.map((doc) => (
                      <div
                        key={doc.id}
                        className="overflow-hidden rounded-xl border border-[#E4E7F2] bg-white"
                      >
                        <div className="h-32 w-full bg-[#F5F6FC]">
                          {renderDocPreview(doc)}
                        </div>
                        <div className="p-3 space-y-1">
                          <div className="text-[11px] font-semibold text-[#0B1020] truncate">
                            {doc.doc_type.replace(/_/g, ' ')}
                          </div>
                          {doc.ai_check_summary && (
                            <div className="text-[10px] text-[#7C849E]">
                              {doc.ai_check_summary}
                            </div>
                          )}
                          {doc.suspicious_flags.length > 0 && (
                            <div className="rounded bg-amber-50 px-2 py-1 text-[10px] font-medium text-amber-800">
                              {doc.suspicious_flags[0]}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Resubmission Form when workspace isn't approved */}
      {!isApproved && (
        <form
          onSubmit={handleResubmit}
          className="rounded-2xl border border-[#6655E8]/30 bg-white p-6 space-y-4"
        >
          <div className="flex items-center gap-2">
            <Upload className="h-4 w-4 text-[#6655E8]" />
            <h2 className="text-[15px] font-semibold text-[#0B1020]">
              Upload Updated Proofs &amp; Resubmit
            </h2>
          </div>

          <div>
            <label className="block text-[12px] font-semibold text-[#0B1020] mb-1">
              Branch for Optional Photo Update
            </label>
            <select
              value={selectedResubmitBranchId}
              onChange={(e) => setSelectedResubmitBranchId(e.target.value)}
              className="w-full max-w-md rounded-xl border border-[#DCE1F0] bg-[#F5F6FC] px-3 py-2 text-[13px] text-[#0B1020]"
            >
              {record.branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.city})
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              {
                label: 'Business License / Proof',
                state: businessRegDoc,
                type: 'business_proof' as const,
                setter: setBusinessRegDoc,
              },
              {
                label: 'Storefront Photo (Optional)',
                state: resubmitStorefront,
                type: 'branch_storefront' as const,
                setter: setResubmitStorefront,
              },
              {
                label: 'Interior Photo (Optional)',
                state: resubmitInterior,
                type: 'branch_interior' as const,
                setter: setResubmitInterior,
              },
              {
                label: 'Branch Address Proof (Optional)',
                state: resubmitAddressProof,
                type: 'branch_address_proof' as const,
                setter: setResubmitAddressProof,
              },
            ].map((slot) => (
              <div
                key={slot.type}
                className="flex flex-col justify-between rounded-xl border border-dashed border-[#C7CEE6] bg-[#F5F6FC] p-3.5 hover:border-[#6655E8]"
              >
                <label className="flex cursor-pointer flex-col">
                  <span className="text-[12px] font-semibold text-[#0B1020]">
                    {slot.label}
                  </span>
                  <span className="mt-1.5 truncate text-[11px] text-[#7C849E]">
                    {slot.state ? slot.state.file_name : 'Attach updated file'}
                  </span>
                  <input
                    type="file"
                    accept="image/*,application/pdf"
                    className="hidden"
                    onChange={(e) =>
                      void handleFilePick(
                        e.target.files?.[0],
                        slot.type,
                        slot.type === 'branch_storefront' ? resubmitChallengeConfirmed : false,
                        slot.setter
                      )
                    }
                  />
                </label>
                {slot.state && (
                  <button
                    type="button"
                    onClick={() => {
                      slot.setter(null);
                      if (slot.type === 'branch_storefront') {
                        setResubmitChallengeConfirmed(false);
                      }
                    }}
                    className="mt-1.5 self-start text-[10px] font-medium text-rose-600 hover:underline"
                  >
                    Remove file
                  </button>
                )}
              </div>
            ))}
          </div>

          {resubmitStorefront && (
            <label className="flex items-center gap-2 text-[12px] text-[#0B1020]">
              <input
                type="checkbox"
                checked={resubmitChallengeConfirmed}
                onChange={(e) => setResubmitChallengeConfirmed(e.target.checked)}
                className="rounded border-[#C7CEE6] text-[#6655E8]"
              />
              <span>
                Optional storefront photo matches fresh-photo code{' '}
                <span className="font-mono font-semibold text-[#6655E8]">
                  {record.challenge_code}
                </span>
              </span>
            </label>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 rounded-xl bg-[#6655E8] px-5 py-2.5 text-[13px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
            >
              <BadgeCheck className="h-4 w-4" />
              <span>{submitting ? 'Submitting...' : 'Submit Updated Verification'}</span>
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
