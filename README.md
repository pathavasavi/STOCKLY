# STOCKLY — One Platform. Every Branch.

A smart multi-tenant, multi-branch retail operations, POS billing, inventory control, purchasing, stock transfer, and demand-forecasting platform built with React, TypeScript, FastAPI, SQLAlchemy, Alembic, and PostgreSQL.

---

## Core Capabilities

- **Multi-Business Tenant Isolation:** Every business workspace maintains isolated branches, product catalogs, suppliers, purchase orders, stock transfers, POS bills, custom festivals, and settings.
- **Role-Based Access Control (RBAC):** Server-enforced permissions across five roles with financial redaction for store-level staff.
- **POS Billing & Checkout Safety:** Barcode/SKU lookup, per-SKU GST calculation, bill-level/item-level discounts, authoritative server-side catalog pricing, unknown-SKU rejection, bill cancellation with stock restoration, and PostgreSQL-backed idempotency protection (`Idempotency-Key`).
- **Inventory & Ledger Auditing:** Row-locked (`SELECT ... FOR UPDATE`) stock updates across opening stock, sales, cancellations/returns, adjustments, purchase receipts, and transfers, preventing negative inventory balances.
- **Suppliers, Purchase Orders & Partial Receiving:** Draft → Pending Approval → Approved → Partially Received / Received lifecycle with supplier SKU mappings and duplicate-receipt prevention.
- **Inter-Branch Stock Transfers:** Draft → Submitted → Approved / Rejected → Dispatched (`TRANSFER_OUT`) → Partially Received / Received (`TRANSFER_IN`) / Cancelled state machine within the same business workspace.
- **Demand Forecasting & Festival Alerts:** Chronological rolling-origin validation (`WAPE`, `MAE`, signed bias), feature ablation gating, Indian festival uplift calendar, and per-branch POS freshness safeguards (`Paused (Stale POS)` when trading data lags by more than 2 days).
- **Workspace Onboarding & Verification:** New business registration with proof document uploads and a dedicated reviewer verification queue.

---

## User Roles & Access Restrictions

| Role | Scope | Key Permissions & Restrictions |
| --- | --- | --- |
| **Owner (`owner_admin`)** | All branches in their business | Full operational access, company profit/margin/cost analytics, PO & transfer approvals, PO receiving, employee management, settings, and workspace verification. |
| **Branch Manager (`branch_manager`)** | Assigned branch only | Branch overview, sales revenue/orders, branch rankings (without competitor financials), local inventory, PO draft/submission, local transfers, and bill cancellation. Cost price, gross profit, margin %, and company-wide figures are redacted. |
| **Cashier (`cashier`)** | Assigned branch POS only | Redirected directly to `/pos`; barcode lookup, bill creation, and branch POS bill history without cost/profit fields or dashboard/admin access. |
| **Inventory Manager (`inventory_manager`)** | Catalog & warehouse scope | Product catalog, inventory adjustments/thresholds, consolidated stock, suppliers, POs/receiving, transfers, and forecasting without POS sales analytics or admin settings. |
| **Verification Reviewer (`reviewer`)** | Global review queue | Workspace/branch verification review and proof document inspection without operational retail access. |

---

## Technology Stack

- **Frontend:** React 19, TypeScript, Vite 6, Tailwind CSS 4, Recharts, Lucide React
- **Backend:** Python 3.13+, FastAPI, Uvicorn, SQLAlchemy 2, Alembic, Pydantic v2, Argon2 (`argon2-cffi`), PyJWT
- **Database:** PostgreSQL (`psycopg` v3)
- **Testing:** `pytest`, `httpx` / FastAPI `TestClient`, TypeScript compiler (`tsc`)

---

## Project Structure

```text
.
├── .gitignore
├── README.md
├── index.html
├── package.json
├── tsconfig.json / tsconfig.app.json / tsconfig.node.json
├── vite.config.ts
├── public/images/
├── src/
│   ├── App.tsx
│   ├── components/
│   │   ├── auth/          # Login & workspace registration UI
│   │   ├── common/        # Shared banners, protected images & controls
│   │   ├── dashboard/     # Overview KPIs, charts, insights & action tables
│   │   ├── layout/        # Sidebar & top navigation
│   │   └── views/         # POS, Inventory, Suppliers, POs, Transfers, Forecasting, Admin
│   ├── context/           # AuthContext & role-based URL routing
│   ├── data/              # Legacy reference data (unused at runtime)
│   ├── services/          # Typed API client (/api/*)
│   ├── types/             # TypeScript domain interfaces
│   └── utils/             # Formatters, live overview selectors, upload helpers
├── tests/                 # Frontend unit tests
└── backend/
    ├── .env.example
    ├── alembic.ini
    ├── alembic/           # Database schema migrations
    ├── app/
    │   ├── main.py        # FastAPI app & CORS configuration
    │   ├── api/           # Auth dependencies & modular route handlers
    │   ├── core/          # Settings, Argon2/JWT security, RBAC matrix
    │   ├── db/            # SQLAlchemy engine, Base & session management
    │   ├── models/        # ORM entities & database constraints
    │   ├── schemas/       # Request/response Pydantic models
    │   └── services/      # Analytics, forecasting, inventory, purchasing, transfers, verification
    ├── requirements.txt
    ├── seed_dev.py        # Idempotent development seed script
    └── tests/             # Pytest suite with protected-DB guard & isolated disposable DBs
```

---

## Prerequisites

- **Node.js** 20+ and **npm**
- **Python** 3.11+ (tested on Python 3.13)
- **PostgreSQL** 15+ running locally or reachable via network

---

## Local Setup Instructions

### 1. Create PostgreSQL Database

```bash
createdb vantage_retail
```

### 2. Configure Backend Environment

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` and set your PostgreSQL credentials plus a strong random `JWT_SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 3. Apply Alembic Migrations

```bash
cd backend
.venv/bin/alembic upgrade head
```

### 4. Seed Development Data (Optional)

The development seed script refuses to run when `APP_ENV=production`. Supply development passwords explicitly via environment variables (or omit them to have `seed_dev.py` generate random passwords and print them once):

```bash
cd backend
DEV_ADMIN_PASSWORD="YourDevAdminPassword!" DEV_STAFF_PASSWORD="YourDevStaffPassword!" .venv/bin/python seed_dev.py
```

### 5. Install Frontend Dependencies

From the repository root:

```bash
npm install
```

---

## Environment Variable Reference (`backend/.env`)

| Variable | Description | Example / Default |
| --- | --- | --- |
| `APP_ENV` | Runtime environment (`development` or `production`) | `development` |
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection string | `postgresql+psycopg://postgres:postgres@localhost:5432/vantage_retail` |
| `JWT_SECRET_KEY` | Signing secret for JWT access tokens (required, no default) | Random 64-char hex string |
| `JWT_ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token & cookie session lifetime in minutes | `480` |
| `COOKIE_SECURE` | Set `true` in production HTTPS deployments | `false` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `STORAGE_BACKEND` | Upload backend (`local` for dev/tests, `supabase`, `s3`, or `r2`) | `local` |
| `S3_ENDPOINT_URL` | Exact S3-compatible endpoint from Supabase Storage → S3 Connection panel | Exact Supabase S3 endpoint |
| `S3_REGION` | Exact Supabase project region from project settings (never `auto`) | e.g., `ap-south-1` |
| `S3_BUCKET_NAME` | Private Supabase bucket name | `stockly-verification` |
| `S3_ACCESS_KEY_ID` | Supabase S3 access key ID | Secret env var |
| `S3_SECRET_ACCESS_KEY` | Supabase S3 secret access key | Secret env var |
| `S3_KEY_PREFIX` | Object key prefix inside bucket | `verification` |
| `R2_*` | Optional Cloudflare R2 equivalents (`R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_REGION`, `R2_KEY_PREFIX`) when `STORAGE_BACKEND=r2` | `R2_REGION=auto` |

Optional frontend environment variable (at build time when frontend and API are on different origins):

- `VITE_API_BASE_URL` — API origin prefix (defaults to `""` to use the Vite dev proxy `/api` → `http://127.0.0.1:8001` or same-origin reverse proxy in production).

---

## Running Development Servers

Start the backend API (`http://127.0.0.1:8001`):

```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Start the frontend dev server (`http://127.0.0.1:5173`) from the project root:

```bash
npm run dev -- --host 127.0.0.1 --port 5173
```

---

## Automated Testing

### Backend Test Suite (`pytest`)
All backend tests use isolated SQLite in-memory databases or disposable PostgreSQL databases created and dropped automatically during the test run. [backend/tests/conftest.py](backend/tests/conftest.py) enforces a `PROTECTED_DATABASES` connection guard preventing tests from connecting to `vantage_retail` or recovery databases.

```bash
cd backend
.venv/bin/pytest -v
```

### Frontend TypeScript Check & Production Build

```bash
npx tsc --noEmit
npm run build
```

---

## Production Deployment Considerations (Vercel + Render)

1. **Secrets & Environment:** Set `APP_ENV=production`, a unique high-entropy `JWT_SECRET_KEY`, and Render PostgreSQL `DATABASE_URL` via environment secrets (`postgres://` and `postgresql://` URLs are normalized automatically to `postgresql+psycopg://`).
2. **HTTPS & Same-Origin Proxy (`vercel.json`):** Replace `https://REPLACE_WITH_RENDER_BACKEND_URL.onrender.com` in [`vercel.json`](vercel.json) with your Render backend URL, leave `VITE_API_BASE_URL` unset/empty on Vercel so requests stay same-origin, and set `COOKIE_SECURE=true` on Render so `HttpOnly; SameSite=Lax; Secure` cookies work reliably across refreshes and deep links (`/((?!api(?:/|$)).*)` → `/index.html`).
3. **CORS & Runtimes:** Restrict `CORS_ORIGINS` on Render to your deployed Vercel origin(s). Python is pinned in [`.python-version`](.python-version) / [`backend/.python-version`](backend/.python-version) (`3.13.6`) and Node `>=20.0.0` is specified in [`package.json`](package.json).
4. **Database Migrations & Reviewer Bootstrap:** Run `alembic upgrade head` from `backend/` on Render deploy, schedule regular `pg_dump -Fc` backups in persistent off-host storage, and **never** run `seed_dev.py` in production. After initial production migrations, provision the first verification reviewer once using environment variables:

```bash
cd backend
APP_ENV=production \
BOOTSTRAP_REVIEWER_NAME="Platform Reviewer" \
BOOTSTRAP_REVIEWER_EMAIL="reviewer@your-domain.com" \
BOOTSTRAP_REVIEWER_PASSWORD="replace-with-strong-password" \
python bootstrap_prod.py
```

5. **Uploaded Verification Proofs (Supabase Storage S3 / R2):** Keep the `stockly-verification` bucket private and configure `STORAGE_BACKEND=supabase` on Render with the exact `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET_NAME`, `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` values from your Supabase Storage S3 Connection panel (Cloudflare R2 remains supported via `STORAGE_BACKEND=r2` and `R2_*` variables). FastAPI streams verified files strictly through authenticated RBAC/tenant-scoped endpoints without exposing public or presigned URLs. If migrating an existing database that has local files in `backend/uploads/`, run a dry run first and then execute the idempotent SHA-256-verified backfill (preserving local files):

```bash
cd backend
python migrate_local_uploads_to_r2.py
STORAGE_BACKEND=supabase python migrate_local_uploads_to_r2.py --execute
```
