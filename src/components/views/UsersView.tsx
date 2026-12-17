import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  Edit3,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  RefreshCw,
  Search,
  Shield,
  UserCheck,
  UserPlus,
  UserX,
  X,
} from 'lucide-react';
import type { UserManagementRecord, UserRole } from '../../types/auth';
import type { Branch } from '../../types/retail';
import {
  ApiError,
  createUserApi,
  fetchUsersApi,
  resetUserPasswordApi,
  updateUserApi,
} from '../../services/api';

interface UsersViewProps {
  branches: Branch[];
  currentUserId: number;
  businessName?: string | null;
}

function generateStrongPassword(): string {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$';
  const bytes = new Uint8Array(12);
  if (typeof window !== 'undefined' && window.crypto?.getRandomValues) {
    window.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  const core = Array.from(bytes, (b) => chars[b % chars.length]).join('');
  return `Ap!${core}`;
}

export function UsersView({ branches, currentUserId, businessName }: UsersViewProps) {
  const [users, setUsers] = useState<UserManagementRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [issuedCreds, setIssuedCreds] = useState<{
    label: string;
    email: string;
    username: string;
    password: string;
  } | null>(null);

  // Create form state
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [role, setRole] = useState<UserRole>('cashier');
  const [branchId, setBranchId] = useState<string>(branches[0]?.id ?? '');
  const [creating, setCreating] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState<'all' | UserRole>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'disabled'>('all');

  // Edit modal state
  const [editingUser, setEditingUser] = useState<UserManagementRecord | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editRole, setEditRole] = useState<UserRole>('cashier');
  const [editBranchId, setEditBranchId] = useState<string>('');
  const [savingEdit, setSavingEdit] = useState(false);

  // Reset password modal state
  const [resetTarget, setResetTarget] = useState<UserManagementRecord | null>(null);
  const [resetCustomPassword, setResetCustomPassword] = useState('');
  const [resetting, setResetting] = useState(false);

  useEffect(() => {
    if (!branchId && branches.length > 0) {
      setBranchId(branches[0].id);
    }
  }, [branches, branchId]);

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const list = await fetchUsersApi();
        setUsers(list);
      } catch (err) {
        setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load staff directory.');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const stats = useMemo(() => {
    return {
      total: users.length,
      active: users.filter((u) => u.is_active).length,
      managers: users.filter((u) => u.role === 'branch_manager').length,
      cashiers: users.filter((u) => u.role === 'cashier').length,
      disabled: users.filter((u) => !u.is_active).length,
    };
  }, [users]);

  const filteredUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return users.filter((u) => {
      if (roleFilter !== 'all' && u.role !== roleFilter) return false;
      if (statusFilter === 'active' && !u.is_active) return false;
      if (statusFilter === 'disabled' && u.is_active) return false;
      if (!q) return true;
      return (
        u.full_name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        u.username.toLowerCase().includes(q) ||
        (u.branch_name ?? '').toLowerCase().includes(q)
      );
    });
  }, [users, searchQuery, roleFilter, statusFilter]);

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);
    setIssuedCreds(null);

    if (!fullName.trim() || !email.trim() || password.length < 8) {
      setErrorMsg('Full name, valid work email, and an 8+ character password are required.');
      return;
    }

    if ((role === 'branch_manager' || role === 'cashier') && !branchId) {
      setErrorMsg('Select a verified branch for Branch Manager and Cashier accounts.');
      return;
    }

    setCreating(true);
    try {
      const assignedBranch = role === 'owner_admin' ? null : branchId;
      const created = await createUserApi({
        ...(username.trim() ? { username: username.trim() } : {}),
        email: email.trim(),
        full_name: fullName.trim(),
        password,
        role,
        branch_id: assignedBranch,
      });
      setUsers((prev) => [...prev, created]);
      setIssuedCreds({
        label: `${created.full_name} (${created.role_label})`,
        email: created.email,
        username: created.username,
        password,
      });
      setSuccessMsg(
        `Created ${created.role_label} account for ${created.email}${
          created.branch_name ? ` (${created.branch_name})` : ''
        }.`
      );
      setFullName('');
      setEmail('');
      setUsername('');
      setPassword('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to create employee account.');
    } finally {
      setCreating(false);
    }
  };

  const handleToggleActive = async (target: UserManagementRecord) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const updated = await updateUserApi(target.id, { is_active: !target.is_active });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setSuccessMsg(
        updated.is_active
          ? `Reactivated ${updated.full_name} (${updated.email}).`
          : `Deactivated ${updated.full_name}. Active sessions were signed out.`
      );
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to update employee status.');
    }
  };

  const openEditModal = (target: UserManagementRecord) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    setEditingUser(target);
    setEditFullName(target.full_name);
    setEditEmail(target.email);
    setEditRole(target.role);
    setEditBranchId(target.branch_id ?? branches[0]?.id ?? '');
  };

  const handleSaveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingUser) return;
    setErrorMsg(null);
    setSuccessMsg(null);

    if (!editFullName.trim() || !editEmail.trim()) {
      setErrorMsg('Full name and email are required.');
      return;
    }
    if ((editRole === 'branch_manager' || editRole === 'cashier') && !editBranchId) {
      setErrorMsg('Branch Manager and Cashier accounts must be assigned to a branch.');
      return;
    }

    setSavingEdit(true);
    try {
      const updated = await updateUserApi(editingUser.id, {
        full_name: editFullName.trim(),
        email: editEmail.trim(),
        role: editRole,
        branch_id: editRole === 'owner_admin' ? '' : editBranchId,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setEditingUser(null);
      setSuccessMsg(`Updated account details for ${updated.full_name}.`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to update employee account.');
    } finally {
      setSavingEdit(false);
    }
  };

  const handleResetPassword = async (useGenerated: boolean) => {
    if (!resetTarget) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    setIssuedCreds(null);

    if (!useGenerated && resetCustomPassword.length < 8) {
      setErrorMsg('Custom reset password must be at least 8 characters.');
      return;
    }

    setResetting(true);
    try {
      const chosenPwd = useGenerated ? undefined : resetCustomPassword;
      const res = await resetUserPasswordApi(resetTarget.id, chosenPwd);
      const displayPwd = res.temporary_password ?? resetCustomPassword;
      setIssuedCreds({
        label: `${resetTarget.full_name} (${resetTarget.role_label})`,
        email: resetTarget.email,
        username: resetTarget.username,
        password: displayPwd,
      });
      setSuccessMsg(res.message);
      setResetTarget(null);
      setResetCustomPassword('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to reset password.');
    } finally {
      setResetting(false);
    }
  };

  const copyCredentials = async () => {
    if (!issuedCreds || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(
        `STOCKLY Login\nEmail: ${issuedCreds.email}\nUsername: ${issuedCreds.username}\nPassword: ${issuedCreds.password}`
      );
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="space-y-5">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3 shadow-sm">
          <div className="text-[11px] font-medium text-[#7C849E]">Workspace Staff</div>
          <div className="mt-1 text-lg font-semibold text-[#0B1020] tabular-nums">{stats.total}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3 shadow-sm">
          <div className="text-[11px] font-medium text-[#7C849E]">Active Accounts</div>
          <div className="mt-1 text-lg font-semibold text-emerald-700 tabular-nums">{stats.active}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3 shadow-sm">
          <div className="text-[11px] font-medium text-[#7C849E]">Branch Managers</div>
          <div className="mt-1 text-lg font-semibold text-[#0B1020] tabular-nums">{stats.managers}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3 shadow-sm">
          <div className="text-[11px] font-medium text-[#7C849E]">Cashiers</div>
          <div className="mt-1 text-lg font-semibold text-[#6655E8] tabular-nums">{stats.cashiers}</div>
        </div>
        <div className="rounded-2xl border border-[#E4E7F2] bg-white px-4 py-3 shadow-sm">
          <div className="text-[11px] font-medium text-[#7C849E]">Disabled</div>
          <div className="mt-1 text-lg font-semibold text-rose-600 tabular-nums">{stats.disabled}</div>
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{successMsg}</span>
        </div>
      )}

      {issuedCreds && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#6655E8]/35 bg-[#F5F6FC] px-4 py-3 text-xs text-[#0B1020]">
          <div className="space-y-0.5">
            <div className="font-semibold text-[#0B1020]">
              Employee Login Credentials — {issuedCreds.label}
            </div>
            <div className="font-mono text-[11px] text-[#3E4766]">
              Email: {issuedCreds.email} · Username: {issuedCreds.username} · Temporary Password:{' '}
              <span className="font-semibold text-[#6655E8]">{issuedCreds.password}</span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={copyCredentials}
              className="inline-flex items-center gap-1 rounded-lg border border-[#D4D9EC] bg-white px-2.5 py-1.5 text-[11px] font-medium text-[#0B1020] hover:bg-slate-50"
            >
              <Copy className="h-3.5 w-3.5 text-[#6655E8]" />
              Copy Credentials
            </button>
            <button
              type="button"
              onClick={() => setIssuedCreds(null)}
              className="rounded-lg p-1 text-[#7C849E] hover:bg-white hover:text-[#0B1020]"
              aria-label="Dismiss credentials banner"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {/* Create Employee Form */}
      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ECEEF6] px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <UserPlus className="h-4 w-4 text-[#6655E8]" />
            <div>
              <h2 className="text-sm font-semibold text-[#0B1020]">
                Create Employee Account
              </h2>
              <p className="text-xs text-[#7C849E]">
                Provision individual Branch Manager, Cashier, or Inventory accounts with enforced email uniqueness and branch assignment
              </p>
            </div>
          </div>
          {businessName && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E4E7F2] bg-[#F5F6FC] px-3 py-1 text-[11px] font-medium text-[#3E4766]">
              <Shield className="h-3.5 w-3.5 text-[#6655E8]" />
              Workspace: {businessName}
            </span>
          )}
        </div>

        <form onSubmit={handleCreateUser} className="grid grid-cols-1 gap-3 p-5 sm:grid-cols-2 lg:grid-cols-6">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#3E4766]">
              Full Name <span className="text-rose-500">*</span>
            </label>
            <input
              type="text"
              placeholder="e.g. Priya Sharma"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#3E4766]">
              Work Email <span className="text-rose-500">*</span>
            </label>
            <input
              type="email"
              placeholder="priya@store.in"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#3E4766]">
              Username <span className="text-[#7C849E]">(optional)</span>
            </label>
            <input
              type="text"
              placeholder="Auto-generated if blank"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
            />
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-[11px] font-medium text-[#3E4766]">
                Password <span className="text-rose-500">*</span>
              </label>
              <button
                type="button"
                onClick={() => {
                  setPassword(generateStrongPassword());
                  setShowPassword(true);
                }}
                className="inline-flex items-center gap-1 text-[10px] font-semibold text-[#6655E8] hover:text-[#5746DB]"
              >
                <RefreshCw className="h-2.5 w-2.5" />
                Generate
              </button>
            </div>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                placeholder="8+ character password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="h-9 w-full rounded-lg border border-slate-200 pl-2.5 pr-8 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                {showPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#3E4766]">
              Role <span className="text-rose-500">*</span>
            </label>
            <select
              aria-label="User Role"
              value={role}
              onChange={(e) => setRole(e.target.value as UserRole)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-700 focus:border-[#6655E8] focus:outline-none"
            >
              <option value="cashier">Cashier (POS Register)</option>
              <option value="branch_manager">Branch Manager</option>
              <option value="owner_admin">Owner / Admin</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#3E4766]">
              Assigned Branch
            </label>
            <div className="flex gap-2">
              <select
                aria-label="Assigned Branch"
                value={role === 'owner_admin' ? '' : branchId}
                disabled={role === 'owner_admin'}
                onChange={(e) => setBranchId(e.target.value)}
                className="h-9 min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2 text-xs text-slate-700 focus:border-[#6655E8] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
              >
                {role === 'owner_admin' ? (
                  <option value="">All Branches</option>
                ) : (
                  <>
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.code} · {b.name}
                      </option>
                    ))}
                  </>
                )}
              </select>

              <button
                type="submit"
                disabled={creating}
                className="inline-flex h-9 shrink-0 items-center gap-1 rounded-xl bg-[#6655E8] px-3.5 text-xs font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
              >
                {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Create'}
              </button>
            </div>
          </div>
        </form>
      </section>

      {/* Employees Directory Table */}
      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#ECEEF6] px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-[#0B1020]">Employee Directory & Access Control</h2>
            <p className="text-xs text-[#7C849E]">
              {filteredUsers.length} of {users.length} accounts shown
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search name, email, branch..."
                className="h-8 w-48 rounded-lg border border-slate-200 pl-8 pr-2.5 text-xs text-slate-800 focus:border-[#6655E8] focus:outline-none"
              />
            </div>
            <select
              aria-label="Filter by role"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value as 'all' | UserRole)}
              className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-700"
            >
              <option value="all">All Roles</option>
              <option value="branch_manager">Branch Managers</option>
              <option value="cashier">Cashiers</option>
              <option value="owner_admin">Owners</option>
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'disabled')}
              className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-700"
            >
              <option value="all">All Statuses</option>
              <option value="active">Active Only</option>
              <option value="disabled">Disabled Only</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[780px] border-collapse text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-4 py-2.5">Employee</th>
                <th className="px-3 py-2.5">Username</th>
                <th className="px-3 py-2.5">Role</th>
                <th className="px-3 py-2.5">Assigned Branch</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                      Loading employee directory...
                    </span>
                  </td>
                </tr>
              ) : filteredUsers.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No matching employee accounts found.
                  </td>
                </tr>
              ) : (
                filteredUsers.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-900">{u.full_name}</div>
                      <div className="text-[11px] text-slate-500">{u.email}</div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-slate-700">
                      {u.username}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
                          u.role === 'owner_admin'
                            ? 'bg-[#6655E8]/12 text-[#5746DB]'
                            : u.role === 'branch_manager'
                              ? 'bg-sky-50 text-sky-700'
                              : u.role === 'cashier'
                                ? 'bg-amber-50 text-amber-800'
                                : 'bg-slate-100 text-slate-700'
                        }`}
                      >
                        {u.role_label}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">
                      {u.branch_name
                        ? u.branch_code
                          ? `${u.branch_code} · ${u.branch_name}`
                          : u.branch_name
                        : 'All Branches'}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          u.is_active
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-rose-50 text-rose-700'
                        }`}
                      >
                        {u.is_active ? 'Active' : 'Disabled'}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {u.id === currentUserId ? (
                        <span className="text-[11px] text-slate-400">Current session</span>
                      ) : (
                        <div className="inline-flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => openEditModal(u)}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Edit3 className="h-3 w-3 text-[#6655E8]" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setErrorMsg(null);
                              setResetTarget(u);
                              setResetCustomPassword('');
                            }}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <KeyRound className="h-3 w-3 text-amber-600" />
                            Reset
                          </button>
                          <button
                            type="button"
                            onClick={() => handleToggleActive(u)}
                            className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium ${
                              u.is_active
                                ? 'border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                                : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                            }`}
                          >
                            {u.is_active ? (
                              <>
                                <UserX className="h-3 w-3" />
                                Disable
                              </>
                            ) : (
                              <>
                                <UserCheck className="h-3 w-3" />
                                Activate
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Edit Employee Modal */}
      {editingUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1020]/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-2xl">
            <div className="mb-4 flex items-center justify-between border-b border-[#ECEEF6] pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#0B1020]">Edit Employee Account</h3>
                <p className="text-xs text-[#7C849E]">{editingUser.username}</p>
              </div>
              <button
                type="button"
                onClick={() => setEditingUser(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Full Name</label>
                <input
                  type="text"
                  value={editFullName}
                  onChange={(e) => setEditFullName(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 px-3 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Email</label>
                <input
                  type="email"
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 px-3 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Role</label>
                <select
                  value={editRole}
                  onChange={(e) => setEditRole(e.target.value as UserRole)}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 focus:border-[#6655E8] focus:outline-none"
                >
                  <option value="cashier">Cashier</option>
                  <option value="branch_manager">Branch Manager</option>
                  <option value="owner_admin">Owner / Admin</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Assigned Branch
                </label>
                <select
                  value={editRole === 'owner_admin' ? '' : editBranchId}
                  disabled={editRole === 'owner_admin'}
                  onChange={(e) => setEditBranchId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 focus:border-[#6655E8] focus:outline-none disabled:bg-slate-50"
                >
                  {editRole === 'owner_admin' ? (
                    <option value="">All Branches</option>
                  ) : (
                    <>
                      {branches.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.code} · {b.name}
                        </option>
                      ))}
                    </>
                  )}
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingUser(null)}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingEdit}
                  className="inline-flex items-center gap-1 rounded-xl bg-[#6655E8] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
                >
                  {savingEdit && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Save Changes
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reset Password Modal */}
      {resetTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1020]/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between border-b border-[#ECEEF6] pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#0B1020]">
                  Reset Employee Password
                </h3>
                <p className="text-xs text-[#7C849E]">
                  {resetTarget.full_name} · {resetTarget.email}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setResetTarget(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="mb-3 text-xs text-slate-600">
              Resetting this employee&apos;s password immediately signs out their existing sessions.
            </p>

            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Set Custom Password (optional, 8+ chars)
                </label>
                <input
                  type="text"
                  value={resetCustomPassword}
                  onChange={(e) => setResetCustomPassword(e.target.value)}
                  placeholder="Leave blank to auto-generate a secure temporary password"
                  className="h-9 w-full rounded-lg border border-slate-200 px-3 text-xs text-slate-900 focus:border-[#6655E8] focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setResetTarget(null)}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={resetting}
                  onClick={() => handleResetPassword(true)}
                  className="inline-flex items-center gap-1 rounded-xl border border-[#6655E8]/35 bg-[#F5F6FC] px-3.5 py-1.5 text-xs font-semibold text-[#5746DB] hover:bg-[#ECEAFD] disabled:opacity-60"
                >
                  {resetting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                  Generate &amp; Reset
                </button>
                {resetCustomPassword.length >= 8 && (
                  <button
                    type="button"
                    disabled={resetting}
                    onClick={() => handleResetPassword(false)}
                    className="inline-flex items-center gap-1 rounded-xl bg-[#6655E8] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[#5746DB] disabled:opacity-60"
                  >
                    Set Custom Password
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
