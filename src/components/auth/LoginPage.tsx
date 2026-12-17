import { useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Building2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
} from 'lucide-react';
import { ApiError } from '../../services/api';
import { StocklyLogo } from '../common/StocklyLogo';
import { WorkspaceRegistrationFlow } from './WorkspaceRegistrationFlow';

interface LoginPageProps {
  onLogin: (identifier: string, password: string) => Promise<void>;
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{
    identifier?: string;
    password?: string;
  }>({});
  const [formError, setFormError] = useState<string | null>(null);

  if (mode === 'register') {
    return (
      <WorkspaceRegistrationFlow
        onBackToLogin={(prefill) => {
          if (prefill) setIdentifier(prefill);
          setMode('login');
        }}
      />
    );
  }

  const validate = () => {
    const errors: { identifier?: string; password?: string } = {};
    if (!identifier.trim()) {
      errors.identifier = 'Enter your work email or username.';
    }
    if (!password) {
      errors.password = 'Enter your password.';
    } else if (password.length < 6) {
      errors.password = 'Password must be at least 6 characters.';
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!validate()) return;

    setSubmitting(true);
    try {
      await onLogin(identifier.trim(), password);
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError('Unable to reach authentication server. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="relative flex min-h-screen w-full flex-col justify-between overflow-x-hidden bg-[#070B18] text-white"
      style={{
        backgroundImage: "url('/images/supermarket-interior.jpg')",
        backgroundSize: 'cover',
        backgroundPosition: 'center',
        backgroundRepeat: 'no-repeat',
      }}
    >
      {/* Full-Viewport Dark Navy Overlay + Subtle Violet Ambient Lighting */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-gradient-to-br from-[#060916]/90 via-[#0A1024]/78 to-[#121633]/88"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_22%_38%,rgba(102,85,232,0.22),transparent_52%),radial-gradient(circle_at_78%_52%,rgba(139,122,248,0.16),transparent_48%)]"
      />

      {/* Split-Screen Main Content */}
      <div className="relative z-10 mx-auto flex w-full max-w-[1320px] flex-1 flex-col justify-center px-5 py-6 sm:px-10 sm:py-10 lg:flex-row lg:items-center lg:gap-10 lg:px-14">
        {/* Left Side (~53%): Prominent STOCKLY Branding & Positioning */}
        <section
          aria-label="STOCKLY platform overview"
          className="w-full pb-6 lg:w-[53%] lg:pr-8 lg:pb-0"
        >
          <div className="max-w-xl space-y-4 sm:space-y-6 lg:space-y-7">
            <StocklyLogo size="hero" />

            <div
              aria-hidden="true"
              className="h-[2px] w-20 rounded-full bg-gradient-to-r from-[#6655E8] via-[#A99BFF] to-transparent"
            />

            <div className="space-y-2.5 sm:space-y-3.5">
              <h1 className="text-3xl font-semibold leading-[1.1] tracking-tight text-white sm:text-4xl lg:text-[3rem] lg:leading-[1.08]">
                One Platform. Every Branch.
              </h1>
              <p className="max-w-md text-sm leading-relaxed text-[#C9D0EC] sm:text-base lg:text-[17px]">
                Smart Multi-Branch Retail Management with AI-Powered Insights.
              </p>
            </div>
          </div>
        </section>

        {/* Right Side (~47%): Dark Translucent Glass Login Card */}
        <main className="w-full lg:flex lg:w-[47%] lg:justify-end">
          <div className="mx-auto w-full max-w-[460px] rounded-2xl border border-[#7C6BF5]/35 bg-[#0B1022]/78 p-6 shadow-[0_24px_70px_-15px_rgba(0,0,0,0.75),0_0_40px_-14px_rgba(102,85,232,0.3)] backdrop-blur-xl sm:p-8 lg:mx-0 lg:p-9">
            <div className="mb-6">
              <div
                className="mb-3.5 h-0.5 w-10 rounded-full bg-gradient-to-r from-[#6655E8] to-[#A99BFF]"
                aria-hidden="true"
              />
              <h2 className="text-2xl font-semibold tracking-tight text-white sm:text-[1.65rem]">
                Welcome to STOCKLY
              </h2>
              <p className="mt-1.5 text-sm text-[#A99BFF]">
                Sign in to your workspace
              </p>
            </div>

            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {formError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-lg border border-rose-400/40 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                  <span>{formError}</span>
                </div>
              )}

              <div>
                <label
                  htmlFor="login-identifier"
                  className="mb-1.5 block text-xs font-medium text-[#E6E8F5]"
                >
                  Email or username
                </label>
                <div className="relative">
                  <Mail
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#A99BFF]/75"
                    aria-hidden="true"
                  />
                  <input
                    id="login-identifier"
                    name="identifier"
                    type="text"
                    autoComplete="username"
                    autoFocus
                    disabled={submitting}
                    value={identifier}
                    onChange={(e) => {
                      setIdentifier(e.target.value);
                      if (fieldErrors.identifier) {
                        setFieldErrors((prev) => ({ ...prev, identifier: undefined }));
                      }
                    }}
                    placeholder="name@stockly.in or username"
                    aria-invalid={Boolean(fieldErrors.identifier)}
                    className={`h-10.5 w-full rounded-lg border bg-[#141B31]/80 pl-9.5 pr-3 text-sm text-white placeholder:text-[#7C849E] focus:bg-[#151C34] focus:outline-none disabled:opacity-60 ${
                      fieldErrors.identifier
                        ? 'border-rose-400/70 focus:border-rose-400'
                        : 'border-white/15 focus:border-[#7B6AF5]'
                    }`}
                  />
                </div>
                {fieldErrors.identifier && (
                  <p className="mt-1.5 text-xs text-rose-300">{fieldErrors.identifier}</p>
                )}
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-xs font-medium text-[#E6E8F5]"
                >
                  Password
                </label>
                <div className="relative">
                  <Lock
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#A99BFF]/75"
                    aria-hidden="true"
                  />
                  <input
                    id="login-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    disabled={submitting}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) {
                        setFieldErrors((prev) => ({ ...prev, password: undefined }));
                      }
                    }}
                    placeholder="Enter your password"
                    aria-invalid={Boolean(fieldErrors.password)}
                    className={`h-10.5 w-full rounded-lg border bg-[#141B31]/80 pl-9.5 pr-10 text-sm text-white placeholder:text-[#7C849E] focus:bg-[#151C34] focus:outline-none disabled:opacity-60 ${
                      fieldErrors.password
                        ? 'border-rose-400/70 focus:border-rose-400'
                        : 'border-white/15 focus:border-[#7B6AF5]'
                    }`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    disabled={submitting}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-[#A99BFF]/80 hover:text-white focus:outline-none"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
                {fieldErrors.password && (
                  <p className="mt-1.5 text-xs text-rose-300">{fieldErrors.password}</p>
                )}
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="mt-1 inline-flex h-10.5 w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-[#6655E8] to-[#7B6AF5] px-4 text-sm font-semibold text-white shadow-[0_8px_24px_-6px_rgba(102,85,232,0.55)] transition-colors hover:from-[#5B4AD8] hover:to-[#6E5CEB] focus:outline-none focus:ring-2 focus:ring-[#A99BFF]/40 disabled:cursor-not-allowed disabled:opacity-70"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Signing in...
                  </>
                ) : (
                  'Sign In'
                )}
              </button>
            </form>

            {/* Divider */}
            <div className="my-5 flex items-center gap-3" role="separator">
              <div className="h-px flex-1 bg-white/12" />
              <span className="text-[11px] font-medium uppercase tracking-[0.12em] text-[#7E87A8]">
                or
              </span>
              <div className="h-px flex-1 bg-white/12" />
            </div>

            <button
              type="button"
              onClick={() => setMode('register')}
              className="flex h-10.5 w-full items-center justify-center gap-2 rounded-lg border border-[#A99BFF]/25 bg-[#151C30]/65 px-4 text-xs font-semibold text-[#EDEFFF] transition-colors hover:border-[#7B6AF5] hover:bg-[#19223B]"
            >
              <Building2 className="h-3.5 w-3.5 text-[#A99BFF]" />
              Create Owner Workspace
            </button>
          </div>
        </main>
      </div>

      {/* Thin Bottom Footer */}
      <footer className="relative z-10 border-t border-white/10 bg-[#060916]/45 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-1 px-5 py-3.5 text-[11px] text-[#A99BFF]/75 sm:flex-row sm:items-center sm:justify-between sm:px-10 lg:px-14">
          <span>STOCKLY · Enterprise Retail Operations Platform</span>
          <span>Role-based &amp; branch-scoped security</span>
        </div>
      </footer>
    </div>
  );
}
