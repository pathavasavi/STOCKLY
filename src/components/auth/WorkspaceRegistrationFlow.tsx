import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Camera,
  CheckCircle2,
  FileCheck2,
  Loader2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Store,
  Trash2,
  Upload,
} from 'lucide-react';
import type {
  BranchSubmissionPayload,
  BusinessVerificationRecord,
  DocumentUploadPayload,
} from '../../types/verification';
import {
  ApiError,
  fetchRegistrationChallengeApi,
  registerWorkspaceApi,
} from '../../services/api';
import { prepareDocumentUpload } from '../../utils/imageUpload';
import { StocklyMark } from '../common/StocklyLogo';

interface WorkspaceRegistrationFlowProps {
  onBackToLogin: (prefillIdentifier?: string) => void;
}

interface BranchDraft {
  code: string;
  name: string;
  area_locality: string;
  pin_code: string;
  city: string;
  state: string;
  region: string;
  street_address: string;
  monthly_target: string;
  storefront_photo: DocumentUploadPayload | null;
  interior_photo: DocumentUploadPayload | null;
  address_proof: DocumentUploadPayload | null;
  challenge_confirmed: boolean;
}

function emptyBranchDraft(idx: number): BranchDraft {
  return {
    code: `BR-0${idx + 1}`,
    name: '',
    area_locality: '',
    pin_code: '',
    city: '',
    state: '',
    region: 'West',
    street_address: '',
    monthly_target: '2500000',
    storefront_photo: null,
    interior_photo: null,
    address_proof: null,
    challenge_confirmed: false,
  };
}

function formatBranchLocation(b: BranchDraft): { city: string; street_address: string } {
  const area = b.area_locality.trim();
  const city = b.city.trim();
  const state = b.state.trim();
  const pin = b.pin_code.trim();
  const baseAddress = b.street_address.trim();

  const formattedCity =
    area && !city.toLowerCase().includes(area.toLowerCase()) ? `${area}, ${city}` : city;

  const lowerAddr = baseAddress.toLowerCase();
  const extraParts = [area, city, state, pin].filter(
    (part) => Boolean(part) && !lowerAddr.includes(part.toLowerCase())
  );
  const fullAddress =
    extraParts.length > 0 ? `${baseAddress}, ${extraParts.join(', ')}` : baseAddress;

  return {
    city: formattedCity.slice(0, 120),
    street_address: fullAddress.slice(0, 400),
  };
}

export function WorkspaceRegistrationFlow({
  onBackToLogin,
}: WorkspaceRegistrationFlowProps) {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [challengeCode, setChallengeCode] = useState('AP-4092');
  const [loadingChallenge, setLoadingChallenge] = useState(false);

  // Step 1: Owner & Business info
  const [fullName, setFullName] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [tradeName, setTradeName] = useState('');
  const [regNumber, setRegNumber] = useState('');
  const [bizCategory, setBizCategory] = useState('Multi-Category Retail');
  const [registeredAddress, setRegisteredAddress] = useState('');
  const [contactPhone, setContactPhone] = useState('');

  // Step 2: Business Proof
  const [businessProof, setBusinessProof] = useState<DocumentUploadPayload | null>(null);

  // Step 3: Branch Details & Optional Photos
  const [branches, setBranches] = useState<BranchDraft[]>([emptyBranchDraft(0)]);

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submittedRecord, setSubmittedRecord] = useState<BusinessVerificationRecord | null>(
    null
  );

  const loadChallenge = async () => {
    setLoadingChallenge(true);
    try {
      const res = await fetchRegistrationChallengeApi();
      setChallengeCode(res.challenge_code);
    } catch {
      // keep fallback challenge code
    } finally {
      setLoadingChallenge(false);
    }
  };

  useEffect(() => {
    void loadChallenge();
  }, []);

  const handleBusinessProofFile = async (file: File | undefined) => {
    if (!file) return;
    setErrorMsg(null);
    try {
      const prepared = await prepareDocumentUpload(file, 'business_proof', false);
      setBusinessProof(prepared);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to process file.');
    }
  };

  const handleBranchFile = async (
    idx: number,
    field: 'storefront_photo' | 'interior_photo' | 'address_proof',
    docType: 'branch_storefront' | 'branch_interior' | 'branch_address_proof',
    file: File | undefined
  ) => {
    if (!file) return;
    setErrorMsg(null);
    try {
      const confirmed =
        field === 'storefront_photo' ? branches[idx].challenge_confirmed : false;
      const prepared = await prepareDocumentUpload(file, docType, confirmed);
      setBranches((prev) =>
        prev.map((b, i) => (i === idx ? { ...b, [field]: prepared } : b))
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to process branch file.');
    }
  };

  const clearBranchFile = (
    idx: number,
    field: 'storefront_photo' | 'interior_photo' | 'address_proof'
  ) => {
    setBranches((prev) =>
      prev.map((b, i) =>
        i === idx
          ? {
              ...b,
              [field]: null,
              ...(field === 'storefront_photo' ? { challenge_confirmed: false } : {}),
            }
          : b
      )
    );
  };

  const validateStep1 = (): boolean => {
    if (
      !fullName.trim() ||
      !username.trim() ||
      !email.trim() ||
      !password ||
      !businessName.trim() ||
      !tradeName.trim() ||
      !regNumber.trim() ||
      !registeredAddress.trim() ||
      !contactPhone.trim()
    ) {
      setErrorMsg('Complete all owner account and legal business fields.');
      return false;
    }
    if (password.length < 8) {
      setErrorMsg('Owner password must be at least 8 characters.');
      return false;
    }
    if (!/^[a-zA-Z0-9_.-]{3,64}$/.test(username.trim())) {
      setErrorMsg('Username must be 3–64 characters using letters, numbers, ., _, or -.');
      return false;
    }
    return true;
  };

  const handleSubmitAll = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!businessProof) {
      setErrorMsg('Upload supporting business registration proof.');
      return;
    }
    for (let i = 0; i < branches.length; i++) {
      const b = branches[i];
      if (
        !b.code.trim() ||
        !b.name.trim() ||
        !b.area_locality.trim() ||
        !b.pin_code.trim() ||
        !b.city.trim() ||
        !b.state.trim() ||
        !b.region.trim() ||
        !b.street_address.trim()
      ) {
        setErrorMsg(
          `Complete branch code, name, area/locality, PIN code, city, state, region, and complete address for Branch #${i + 1}.`
        );
        return;
      }
      if (!/^[A-Za-z0-9 -]{4,12}$/.test(b.pin_code.trim())) {
        setErrorMsg(`Enter a valid PIN / postal code for Branch #${i + 1}.`);
        return;
      }
      if (b.street_address.trim().length < 5) {
        setErrorMsg(`Enter a complete street address (at least 5 characters) for Branch #${i + 1}.`);
        return;
      }
    }

    setSubmitting(true);
    try {
      const branchPayloads: BranchSubmissionPayload[] = branches.map((b) => {
        const formatted = formatBranchLocation(b);
        return {
          code: b.code.trim().toUpperCase(),
          name: b.name.trim(),
          city: formatted.city,
          region: b.region.trim(),
          street_address: formatted.street_address,
          monthly_target: Math.max(0, Number(b.monthly_target) || 0),
          ...(b.storefront_photo
            ? {
                storefront_photo: {
                  ...b.storefront_photo,
                  challenge_code_confirmed: b.challenge_confirmed,
                },
              }
            : {}),
          ...(b.interior_photo ? { interior_photo: b.interior_photo } : {}),
          ...(b.address_proof ? { address_proof: b.address_proof } : {}),
        };
      });

      const hasAnyStorefront = branches.some((b) => Boolean(b.storefront_photo));
      const created = await registerWorkspaceApi({
        full_name: fullName.trim(),
        username: username.trim().toLowerCase(),
        email: email.trim().toLowerCase(),
        password,
        business_name: businessName.trim(),
        trade_name: tradeName.trim(),
        registration_number: regNumber.trim(),
        business_category: bizCategory.trim(),
        registered_address: registeredAddress.trim(),
        contact_phone: contactPhone.trim(),
        ...(hasAnyStorefront ? { challenge_code: challengeCode } : {}),
        business_proof: businessProof,
        branches: branchPayloads,
      });
      setSubmittedRecord(created);
      setStep(4);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to submit workspace registration.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F5F6FC] text-[#0B1020]">
      {/* Dark Navy Top Strip */}
      <header className="border-b border-white/10 bg-[#0B1020] px-6 py-4 text-white">
        <div className="mx-auto flex max-w-4xl items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#8E7CFF]/40 bg-gradient-to-br from-[#161D3A] via-[#10162E] to-[#0B1020] shadow-[0_4px_14px_rgba(102,85,232,0.35)]">
              <StocklyMark className="h-[22px] w-[22px]" />
            </div>
            <div>
              <span className="block text-sm font-semibold tracking-tight">STOCKLY</span>
              <span className="block text-[10px] font-medium uppercase tracking-wider text-[#A99BFF]">
                Owner Workspace Verification
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onBackToLogin()}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/15 bg-[#151C30] px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-[#A99BFF]/40 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Sign In
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        {/* Progress Stepper */}
        <div className="mb-6 grid grid-cols-4 gap-2 rounded-xl border border-[#E4E6F2] bg-white p-3">
          {[
            { n: 1, label: 'Owner & Business' },
            { n: 2, label: 'Business Proof' },
            { n: 3, label: 'Branch Details' },
            { n: 4, label: 'Review Status' },
          ].map((s) => (
            <div
              key={s.n}
              className={`flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium ${
                step === s.n
                  ? 'bg-[#6655E8]/10 text-[#6655E8]'
                  : step > s.n
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'text-[#7C849E]'
              }`}
            >
              <span
                className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${
                  step === s.n
                    ? 'bg-[#6655E8] text-white'
                    : step > s.n
                      ? 'bg-emerald-600 text-white'
                      : 'bg-slate-200 text-slate-600'
                }`}
              >
                {s.n}
              </span>
              <span className="truncate">{s.label}</span>
            </div>
          ))}
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="mb-4 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="rounded-xl border border-[#E4E6F2] bg-white shadow-xs">
          {step === 1 && (
            <div className="p-6 space-y-5">
              <div className="border-b border-[#E4E6F2] pb-4">
                <h1 className="text-base font-semibold text-[#0B1020]">
                  Register Owner Business Workspace
                </h1>
                <p className="mt-1 text-xs text-[#7C849E]">
                  Public registration creates a pending Owner workspace subject to verification review. Branch Managers and Cashiers are invited after approval.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                    Owner Full Name *
                  </label>
                  <input
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Anika Verma"
                    className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                    Work Email *
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="owner@company.in"
                    className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                    Username *
                  </label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="anika.owner"
                    className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                    Password * (min 8 chars)
                  </label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                  />
                </div>
              </div>

              <div className="border-t border-[#E4E6F2] pt-4">
                <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-[#0B1020]">
                  <Building2 className="h-4 w-4 text-[#6655E8]" />
                  <span>Registered Retail Entity Information</span>
                </div>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      Legal Business Name *
                    </label>
                    <input
                      type="text"
                      value={businessName}
                      onChange={(e) => setBusinessName(e.target.value)}
                      placeholder="Verma Retail Enterprises Pvt. Ltd."
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      Store / Trade Brand Name *
                    </label>
                    <input
                      type="text"
                      value={tradeName}
                      onChange={(e) => setTradeName(e.target.value)}
                      placeholder="Verma Mart"
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      GSTIN / Registration Number *
                    </label>
                    <input
                      type="text"
                      value={regNumber}
                      onChange={(e) => setRegNumber(e.target.value)}
                      placeholder="27AABCV1234F1Z5"
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs font-mono uppercase focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      Contact Phone *
                    </label>
                    <input
                      type="text"
                      value={contactPhone}
                      onChange={(e) => setContactPhone(e.target.value)}
                      placeholder="+91 98201 11223"
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      Retail Category
                    </label>
                    <input
                      type="text"
                      value={bizCategory}
                      onChange={(e) => setBizCategory(e.target.value)}
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                      Registered Office Address *
                    </label>
                    <input
                      type="text"
                      value={registeredAddress}
                      onChange={(e) => setRegisteredAddress(e.target.value)}
                      placeholder="Street, Area, City, PIN"
                      className="h-9 w-full rounded-lg border border-[#E4E6F2] px-3 text-xs focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg(null);
                    if (validateStep1()) setStep(2);
                  }}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#6655E8] px-4 text-xs font-semibold text-white transition-colors hover:bg-[#5645D6]"
                >
                  Continue to Business Proof
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="p-6 space-y-5">
              <div className="border-b border-[#E4E6F2] pb-4">
                <h2 className="text-base font-semibold text-[#0B1020]">
                  Upload Supporting Business Proof
                </h2>
                <p className="mt-1 text-xs text-[#7C849E]">
                  Provide GST certificate, Shop &amp; Establishment license, or incorporation document (PNG, JPG, WebP, or PDF, max 8 MB). Documents are restricted strictly to authorized reviewers.
                </p>
              </div>

              <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-[#6655E8]/35 bg-[#F5F6FC] p-8 text-center transition-colors hover:border-[#6655E8]">
                <Upload className="h-6 w-6 text-[#6655E8]" />
                <span className="mt-2 text-xs font-semibold text-[#0B1020]">
                  {businessProof
                    ? `Selected: ${businessProof.file_name}`
                    : 'Click to upload business registration proof'}
                </span>
                <span className="mt-1 text-[11px] text-[#7C849E]">
                  SHA-256 checksum &amp; duplicate inspection run upon submission
                </span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,application/pdf"
                  className="hidden"
                  onChange={(e) => handleBusinessProofFile(e.target.files?.[0])}
                />
              </label>

              {businessProof && (
                <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-800">
                  <FileCheck2 className="h-4 w-4 shrink-0" />
                  <span>
                    Ready: <strong>{businessProof.file_name}</strong> ({businessProof.mime_type})
                  </span>
                </div>
              )}

              <div className="flex justify-between pt-2">
                <button
                  type="button"
                  onClick={() => setStep(1)}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E4E6F2] px-4 text-xs font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (!businessProof) {
                      setErrorMsg('Upload supporting business proof before continuing.');
                      return;
                    }
                    setErrorMsg(null);
                    setStep(3);
                  }}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#6655E8] px-4 text-xs font-semibold text-white hover:bg-[#5645D6]"
                >
                  Continue to Branch Details
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}

          {step === 3 && (
            <form onSubmit={handleSubmitAll} className="p-6 space-y-5">
              <div className="border-b border-[#E4E6F2] pb-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-[#0B1020]">
                      Add Branch Details
                    </h2>
                    <p className="mt-1 text-xs text-[#7C849E]">
                      Provide complete branch identity and location details. Branch photos and address proof are optional—you can submit without them or attach any you have ready.
                    </p>
                  </div>
                  <div className="flex items-center gap-2 rounded-lg border border-[#6655E8]/30 bg-[#6655E8]/8 px-3 py-2">
                    <Camera className="h-4 w-4 text-[#6655E8]" />
                    <div className="text-xs">
                      <span className="block text-[10px] font-medium uppercase tracking-wider text-[#7C849E]">
                        Fresh-Photo Code (Optional)
                      </span>
                      <span className="font-mono text-sm font-bold text-[#0B1020]">
                        {challengeCode}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={loadChallenge}
                      disabled={loadingChallenge}
                      title="Generate new challenge code"
                      className="rounded p-1 text-[#6655E8] hover:bg-[#6655E8]/15"
                    >
                      <RefreshCw
                        className={`h-3.5 w-3.5 ${loadingChallenge ? 'animate-spin' : ''}`}
                      />
                    </button>
                  </div>
                </div>
              </div>

              <div className="space-y-5">
                {branches.map((br, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-[#E4E6F2] bg-[#F5F6FC]/60 p-4 space-y-4"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-xs font-semibold text-[#0B1020]">
                        <Store className="h-4 w-4 text-[#6655E8]" />
                        <span>Branch #{idx + 1}</span>
                      </div>
                      {branches.length > 1 && (
                        <button
                          type="button"
                          onClick={() =>
                            setBranches((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="inline-flex items-center gap-1 text-[11px] text-rose-600 hover:underline"
                        >
                          <Trash2 className="h-3 w-3" />
                          Remove
                        </button>
                      )}
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          Branch Code *
                        </label>
                        <input
                          type="text"
                          value={br.code}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, code: e.target.value } : row
                              )
                            )
                          }
                          placeholder="MUM-02"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs font-mono uppercase"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          Branch Name *
                        </label>
                        <input
                          type="text"
                          value={br.name}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, name: e.target.value } : row
                              )
                            )
                          }
                          placeholder="Bandra Flagship"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          Area / Locality *
                        </label>
                        <input
                          type="text"
                          value={br.area_locality}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, area_locality: e.target.value } : row
                              )
                            )
                          }
                          placeholder="Bandra West"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          PIN Code *
                        </label>
                        <input
                          type="text"
                          value={br.pin_code}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, pin_code: e.target.value } : row
                              )
                            )
                          }
                          placeholder="400050"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs font-mono"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          City *
                        </label>
                        <input
                          type="text"
                          value={br.city}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, city: e.target.value } : row
                              )
                            )
                          }
                          placeholder="Mumbai"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          State *
                        </label>
                        <input
                          type="text"
                          value={br.state}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, state: e.target.value } : row
                              )
                            )
                          }
                          placeholder="Maharashtra"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          Region *
                        </label>
                        <select
                          value={br.region}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, region: e.target.value } : row
                              )
                            )
                          }
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        >
                          <option value="West">West</option>
                          <option value="South">South</option>
                          <option value="North">North</option>
                          <option value="East">East</option>
                        </select>
                      </div>
                      <div className="sm:col-span-2">
                        <label className="mb-1 block text-xs font-medium text-[#0B1020]">
                          Complete Street Address *
                        </label>
                        <input
                          type="text"
                          value={br.street_address}
                          onChange={(e) =>
                            setBranches((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, street_address: e.target.value } : row
                              )
                            )
                          }
                          placeholder="Shop 4, Hill Road, Near Lucky Junction"
                          className="h-8 w-full rounded-lg border border-[#E4E6F2] bg-white px-2.5 text-xs"
                        />
                      </div>
                    </div>

                    {/* Optional Branch Photos & Proof Uploads */}
                    <div className="space-y-2.5 border-t border-[#E4E6F2] pt-3">
                      <div className="flex items-center justify-between text-[11px] text-[#7C849E]">
                        <span className="font-semibold text-[#0B1020]">
                          Branch Photos &amp; Proof (Optional)
                        </span>
                        <span>Not required to submit; verified storefront photos appear in Branch Rankings</span>
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div className="rounded-lg border border-[#E4E6F2] bg-white p-3 text-xs">
                          <label className="flex cursor-pointer flex-col">
                            <span className="font-semibold text-[#0B1020]">
                              Storefront Photo (Optional)
                            </span>
                            <span className="mt-0.5 text-[10px] text-[#7C849E]">
                              Show exterior &amp; visible signboard
                            </span>
                            <span className="mt-2 truncate text-[11px] font-medium text-[#6655E8]">
                              {br.storefront_photo
                                ? br.storefront_photo.file_name
                                : 'Choose PNG/JPG/WebP'}
                            </span>
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp"
                              className="hidden"
                              onChange={(e) =>
                                void handleBranchFile(
                                  idx,
                                  'storefront_photo',
                                  'branch_storefront',
                                  e.target.files?.[0]
                                )
                              }
                            />
                          </label>
                          {br.storefront_photo && (
                            <button
                              type="button"
                              onClick={() => clearBranchFile(idx, 'storefront_photo')}
                              className="mt-1.5 text-[10px] font-medium text-rose-600 hover:underline"
                            >
                              Remove file
                            </button>
                          )}
                        </div>

                        <div className="rounded-lg border border-[#E4E6F2] bg-white p-3 text-xs">
                          <label className="flex cursor-pointer flex-col">
                            <span className="font-semibold text-[#0B1020]">
                              Interior Photo (Optional)
                            </span>
                            <span className="mt-0.5 text-[10px] text-[#7C849E]">
                              Show aisles / billing counter
                            </span>
                            <span className="mt-2 truncate text-[11px] font-medium text-[#6655E8]">
                              {br.interior_photo
                                ? br.interior_photo.file_name
                                : 'Choose PNG/JPG/WebP'}
                            </span>
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp"
                              className="hidden"
                              onChange={(e) =>
                                void handleBranchFile(
                                  idx,
                                  'interior_photo',
                                  'branch_interior',
                                  e.target.files?.[0]
                                )
                              }
                            />
                          </label>
                          {br.interior_photo && (
                            <button
                              type="button"
                              onClick={() => clearBranchFile(idx, 'interior_photo')}
                              className="mt-1.5 text-[10px] font-medium text-rose-600 hover:underline"
                            >
                              Remove file
                            </button>
                          )}
                        </div>

                        <div className="rounded-lg border border-[#E4E6F2] bg-white p-3 text-xs">
                          <label className="flex cursor-pointer flex-col">
                            <span className="font-semibold text-[#0B1020]">
                              Branch Address Proof (Optional)
                            </span>
                            <span className="mt-0.5 text-[10px] text-[#7C849E]">
                              Lease deed or utility bill
                            </span>
                            <span className="mt-2 truncate text-[11px] font-medium text-[#6655E8]">
                              {br.address_proof
                                ? br.address_proof.file_name
                                : 'Choose PNG/JPG/PDF'}
                            </span>
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp,application/pdf"
                              className="hidden"
                              onChange={(e) =>
                                void handleBranchFile(
                                  idx,
                                  'address_proof',
                                  'branch_address_proof',
                                  e.target.files?.[0]
                                )
                              }
                            />
                          </label>
                          {br.address_proof && (
                            <button
                              type="button"
                              onClick={() => clearBranchFile(idx, 'address_proof')}
                              className="mt-1.5 text-[10px] font-medium text-rose-600 hover:underline"
                            >
                              Remove file
                            </button>
                          )}
                        </div>
                      </div>

                      {br.storefront_photo && (
                        <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#0B1020]">
                          <input
                            type="checkbox"
                            checked={br.challenge_confirmed}
                            onChange={(e) =>
                              setBranches((prev) =>
                                prev.map((row, i) =>
                                  i === idx
                                    ? { ...row, challenge_confirmed: e.target.checked }
                                    : row
                                )
                              )
                            }
                            className="h-3.5 w-3.5 rounded border-slate-300 text-[#6655E8]"
                          />
                          <span>
                            Optional storefront photo includes fresh-photo code{' '}
                            <strong className="font-mono">{challengeCode}</strong>
                          </span>
                        </label>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setStep(2)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E4E6F2] px-3.5 text-xs font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setBranches((prev) => [...prev, emptyBranchDraft(prev.length)])
                    }
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#6655E8]/40 px-3.5 text-xs font-medium text-[#6655E8] hover:bg-[#6655E8]/5"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add Another Branch
                  </button>
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex h-9 items-center gap-2 rounded-lg bg-[#6655E8] px-5 text-xs font-semibold text-white hover:bg-[#5645D6] disabled:opacity-60"
                >
                  {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Submit Workspace for Verification
                </button>
              </div>
            </form>
          )}

          {step === 4 && submittedRecord && (
            <div className="p-6 space-y-5">
              <div className="flex items-start gap-3 rounded-xl border border-[#6655E8]/25 bg-[#F5F6FC] p-4">
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#6655E8]" />
                <div>
                  <h2 className="text-sm font-semibold text-[#0B1020]">
                    Workspace Submitted — Verification {submittedRecord.verification_status}
                  </h2>
                  <p className="mt-1 text-xs text-[#7C849E]">
                    Your business <strong>{submittedRecord.trade_name}</strong> has been queued for authorized reviewer inspection. Full analytics, inventory, POS, and team management unlock once approved.
                  </p>
                </div>
              </div>

              {submittedRecord.suspicious_count > 0 && (
                <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <div>
                    <p className="font-semibold">
                      {submittedRecord.suspicious_count} uploaded item(s) flagged for reviewer scrutiny
                    </p>
                    <p className="mt-0.5">
                      Automated duplicate, perceptual similarity, or quality checks flagged potential issues. Sign in to review details or upload a replacement business document if requested.
                    </p>
                  </div>
                </div>
              )}

              {submittedRecord.business_documents.length > 0 && (
                <div className="rounded-lg border border-[#E4E6F2] p-3 text-xs space-y-1.5">
                  <div className="font-semibold text-[#0B1020]">Business Proof Documents</div>
                  {submittedRecord.business_documents.map((doc) => (
                    <div
                      key={doc.id}
                      className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#7C849E]"
                    >
                      <span>
                        {doc.doc_type}: <strong className="text-[#0B1020]">{doc.file_name}</strong>
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          doc.is_suspicious
                            ? 'bg-amber-50 text-amber-700'
                            : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        {doc.is_suspicious && <AlertTriangle className="h-2.5 w-2.5" />}
                        {doc.duplicate_status} · {doc.quality_status}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-2">
                {submittedRecord.branches.map((br) => (
                  <div
                    key={br.id}
                    className="rounded-lg border border-[#E4E6F2] p-3 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[#0B1020]">
                        {br.code} · {br.name} ({br.city})
                      </span>
                      <span className="rounded bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">
                        {br.verification_status}
                      </span>
                    </div>
                    <div className="text-[11px] text-[#7C849E]">
                      Region: {br.region} · Address: {br.street_address || 'On file'}
                    </div>
                    <div className="space-y-1">
                      {br.documents.map((doc) => (
                        <div
                          key={doc.id}
                          className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#7C849E]"
                        >
                          <span>
                            {doc.doc_type}: <strong className="text-[#0B1020]">{doc.file_name}</strong>
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              doc.is_suspicious
                                ? 'bg-amber-50 text-amber-700'
                                : 'bg-emerald-50 text-emerald-700'
                            }`}
                          >
                            {doc.is_suspicious && <AlertTriangle className="h-2.5 w-2.5" />}
                            {doc.duplicate_status} · {doc.quality_status}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => onBackToLogin(username.trim().toLowerCase())}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#6655E8] px-5 text-xs font-semibold text-white hover:bg-[#5645D6]"
                >
                  Continue to Sign In
                </button>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
