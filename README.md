# QuickNote

Billing software for a supermarket or grocery store. A cashier scans barcodes, types product names or speaks the order. The server prices the bill from the product list, works out GST, takes cash, UPI or card payments and prints an 80 mm receipt. The owner gets a dashboard with sales, profit and GST, plus stock control and staff accounts.

One installation serves many stores. Each shop signs up from the sign-in page, gets a store code, and sees only its own products, bills, customers, staff and reports.

[REQUIREMENTS.md](REQUIREMENTS.md) lists everything a store owner asked for. Phase 1 is built, and so is much of phase 2 (marked "built").

## What it does

| Area | Features |
|---|---|
| **Billing** (`#/pos`) | Barcode scan, name search, `3*atta` adds three, voice entry. Items sold by the piece or by weight. Bill discount as an amount or %, with a limit for cashiers. Rounding to the rupee. Cash with change, UPI, card, khata (credit) or split payment. Customer phone. Buyer GSTIN and name for B2B invoices. Hold and resume bills. **Open orders** for food shops: save a bill as an order, numbered Order #1, #2… afresh each day, with an optional table or customer name; add to it from any device as they order more, and pay once when they leave. 80 mm GST tax invoice with invoice number and HSN. Keyboard shortcuts: F2 search, F4 pay, F8 hold. |
| **Shifts** | Open a shift with the opening cash; close it by counting notes and coins. Expected cash = opening + cash sales + cash khata collections − cash refunds; the difference is shown and printed. Managers see past shifts on the Bills page. |
| **Bills** | Search by bill or invoice number, filter, reprint, share on WhatsApp, CSV export. A bill is final once it is paid and cannot be cancelled; managers return items against it instead, which issues a numbered credit note (`PREFIX/CN/26-27/N`) and puts the stock back. |
| **GST** (`#/gst`) | GSTR-1 summary for a month or quarter: B2B invoices, B2C by rate, credit notes, HSN summary and document series, net of returns. CSV downloads laid out like the GST offline tool. Lists products sold without an HSN code. |
| **Dashboard** | Sales (net of returns), profit, margin, bills and average bill compared with the previous period. Trend chart, peak hours, top products, categories, payment methods, cashiers, GST by rate. CSV export. |
| **Products** | Barcode, category, unit, MRP, price, cost, GST rate, HSN code, reorder level. CSV import and export. Products that have been sold are hidden rather than deleted. |
| **Stock** | Updated automatically on every sale. Goods received, damaged and count corrections, each with a note. Full history and a low-stock list. |
| **Customers** | Built from phone numbers on bills: visits, total spent, last visit. Khata: credit limit, balance owed, ledger, collect payments at the counter or from the list, WhatsApp reminder. |
| **Staff** | Owner, manager and cashier roles. Activity log of large discounts, price, stock and user changes. Lockout after repeated wrong passwords. Owners who forget their password get a 6-digit code at their recovery email ("Forgot password?" on the sign-in page); managers and cashiers are reset by their owner. |
| **Your data** | The owner downloads everything (products, bills, payments, credit notes, customers, khata, shifts, stock, activity) as a ZIP of CSVs from Settings. Terms, privacy and refund pages at `#/legal/…`. |
| **App** | Installs as an app (PWA). Shows a banner when offline. A getting-started checklist guides new owners. |
| **Stores** | Any shop can create its own store. Staff sign in with the store code, a username and a password; the device remembers the store code. Bill numbers run 1, 2, 3… within each store. |

### Platform admin (`/#/admin`)

The admin console is for the people who run the service, not for shops. Admins have their own accounts, separate from every store. They can only be created on the server:

```bash
cd backend
python manage.py create-admin priya --name "Priya (support)"   # asks for a password, at least 12 characters
python manage.py reset-admin priya                              # new password; signs them out everywhere
python manage.py disable-admin priya
python manage.py set-admin-email priya priya@example.com     # where "Forgot password?" codes go
python manage.py list-admins
# Docker: docker compose exec app python manage.py create-admin priya
```

Admins sign in at `/#/admin`. Sessions last 12 hours. There an admin can:

- see figures for the whole service (stores, active and suspended, stores billing this week, bills and sales over 30 days) and the list of stores, with search by name, code, phone or owner username;
- open a store to see its owner, contact details, staff, bills and sales, and its recent activity;
- **suspend** a store with a reason, for example an unpaid subscription. Everyone in it is signed out and can't sign in again. **Reactivate** it to let them back in. Their data is kept either way;
- **reset a staff member's password** for a locked-out owner. The temporary password is shown once;
- keep private **notes** on a store (plan, payment dates, contacts).

Every admin action goes into the admin activity log. Suspensions and password resets also show in the store's own activity log as "QuickNote support", so owners can see what was done to their store. A store's sign-in can't reach the admin API, and an admin's sign-in can't reach a store's API.

### Plans and payments

Each store is on a plan, which sets how many staff accounts and products it can have and whether voice entry is included. Billing, GST, stock and reports work on every plan.

| Plan | Price (incl. GST) | Staff | Products | Voice |
|---|---|---|---|---|
| Free | ₹0 | 1 | 100 | no |
| Basic | ₹299 a month or ₹2,990 a year | 3 | 1,000 | yes |
| Pro | ₹599 a month or ₹5,990 a year | any | any | yes |

These are the starting plans. Admins change prices and limits, add plans and hide them on the console's **Plans** page.

- **Trial.** A new store gets a 14-day trial of Pro (`TRIAL_PLAN`, `TRIAL_DAYS`). Stores that existed before plans were added got 30 days.
- **Paying.** The owner opens **Plan** and pays monthly or yearly with Razorpay (UPI, card, net banking). Paying for the current plan adds the period to its end. Switching plans starts the new plan today, and the unused part of the old one becomes extra days at the new plan's price.
- **When a plan ends,** the store keeps it for 5 more days with a reminder, then moves to Free. Nothing stops working and no data is lost, but the store can't add staff or products beyond Free's limits until it pays. Owners see a reminder from 7 days before a trial or paid plan ends.
- **Paying by hand.** For cash, bank transfer or UPI to your own account, an admin opens the store in the console and chooses **Record a payment**. **Set plan** puts a store on any plan until a date without a payment, for an offer or to fix a mistake. Both appear in the store's activity log.

To take payments online, create API keys in the Razorpay dashboard and set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`. Use test keys (`rzp_test_…`) first. Also add a webhook for `payment.captured` and `order.paid` pointing to `https://<your site>/api/payments/razorpay/webhook`, and set its secret as `RAZORPAY_WEBHOOK_SECRET`. The webhook counts a payment even if the owner closes the browser before the app hears back. Without the keys, the Plan page tells owners to contact support.

### Roles

| | Cashier | Manager | Owner |
|---|---|---|---|
| Billing, today's and yesterday's bills | ✓ | ✓ | ✓ |
| All bills, dashboard, products, stock, customers | | ✓ | ✓ |
| Cost and profit figures | | ✓ | ✓ |
| Staff accounts, store settings, activity log | | | ✓ |

## Architecture

```
React 19 + Vite  ──/api──▶  FastAPI  ──SQLAlchemy──▶  SQLite (local) or PostgreSQL (hosted)
                               └── Gemini / Groq Whisper (voice entry only)
```

- All money is stored and sent as whole **paise** (₹1 = 100), so totals never drift.
- The server prices every bill itself. The browser's numbers are only a preview.
- Prices include GST. Tax per line = price × rate ÷ (100 + rate).
- Each bill line keeps a copy of the product's name, price, cost and GST rate at the time of sale. Later price changes don't alter old bills or reports.
- Every stock change writes a row to `stock_movements`.
- **Stores are kept apart in one database.** Every table that belongs to a store has a `store_id`. Once a request has signed in, [`tenancy.py`](backend/tenancy.py) adds `store_id = <that store>` to every query on those tables (including `db.get()`, joins, subqueries and lazy loads) and stamps new rows with the store. Code doesn't filter by store itself. A query on a store's table before the store is known raises an error rather than reading all stores. Sign-in and start-up use `with all_stores(db):` explicitly.
- Usernames, product and category names, barcodes and customer phones are unique within a store, so two shops can both have a `ravi` or the same barcode.
- Sign-in uses a bearer token. The server stores only the token's SHA-256 hash, and sessions expire after 7 days. Passwords are hashed with scrypt.

```
backend/
  main.py           app, security headers, health check, serves the built frontend
  database.py       engine; DATABASE_URL picks SQLite or PostgreSQL
  tenancy.py        keeps each store's rows apart (see above)
  tables.py         database tables
  migrations/       Alembic migrations, applied on start-up
  models.py         API request and response shapes
  routers/          auth.py (sign-in, staff, settings) · catalog.py (products, stock) · sales.py (bills, reports, voice)
                    admin.py (platform admin: stores, plans, payments, suspensions, password resets)
                    subscription.py (a store's plan, Razorpay checkout and webhook)
  manage.py         server-only tasks: create and manage platform admins
  services/         billing, catalog, reports, security, setup (runs the migrations)
                    extraction, transcription, matching (voice entry)
  backup.py         database backup script
  tests/            API tests (pytest)
frontend/src/
  pages/            Pos, Bills, Dashboard, Products, Inventory, Customers, Staff, Settings, SignIn
  pages/admin/      the platform admin console at #/admin
  components/       Receipt, PaymentDialog, BillDialog, BarChart, AudioRecorder, ui/
  lib/              formatting, data loading, app context
  services/api.js   every API call
```

## Run it locally

You need Python 3.11+ and Node 20+.

On Windows, once the dependencies are installed, start both development servers from the project root in PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\dev.ps1
```

Open http://localhost:5173, or forward port 5173 in VS Code to use the app on your phone. Press Ctrl+C to stop both servers.

```bash
# Backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add GEMINI_API_KEY and/or GROQ_API_KEY for voice entry
uvicorn main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173, /api is proxied to :8000
```

On first visit, choose **Create your store** on the sign-in page. Give the store a name and a store code (suggested from the name, e.g. `fresh-mart`), and create the owner account. Then fill in the store details (address, GSTIN, receipt footer) under Settings, and add staff under Staff. Staff sign in with the store code, their username and their password. Settings shows the store code.

Managers and owners can add products from the Products page or straight from the billing screen (the **New product** tile, or **Add it as a new product** when a search or barcode finds nothing). Each product can have a photo, taken with the tablet camera or picked from the gallery. Photos are shrunk to about 640px in the browser and stored in the database, so they are included in backups. Photo URLs are public, because `<img>` tags can't send the sign-in token.

Without `DATABASE_URL` the data lives in `backend/orders.sqlite3`.

A database from before multi-store support becomes store 1 the first time this version starts. Its store code is made from the store name (`Fresh Mart` → `fresh-mart`, and the log prints it). Bill numbers carry on from the old bill numbers. Back the database up before upgrading. The menus and orders of the much older voice-ordering version are no longer imported. Start such a database with the previous release first.

Voice entry needs an API key. Everything else works without one.

## Host it

The `Dockerfile` builds the frontend and serves it from FastAPI on one port, so the app and API share an origin and no CORS setup is needed.

**With PostgreSQL (recommended for hosting):**

```bash
cp backend/.env.example backend/.env       # add the API keys
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d --build               # app on port 8000
```

**Single container with SQLite** (one shop, one server):

```bash
docker build -t quicknote .
docker run -d -p 8000:8000 -v quicknote-data:/data --env-file backend/.env quicknote
```

**On a platform** (Cloud Run, Render, Railway, Fly.io and similar): deploy the Dockerfile and attach a managed PostgreSQL database. Set `DATABASE_URL` to its connection string; `postgres://` URLs are accepted. The app listens on `$PORT` when the platform sets it.

For Cloud Run, connect Cloud SQL PostgreSQL and provide the connection URL through Secret Manager. For an attached Cloud SQL instance, the URL can use its Unix socket, for example `postgresql+psycopg://USER:URL_ENCODED_PASSWORD@/quicknote?host=/cloudsql/PROJECT:REGION:INSTANCE`. Cloud Run startup rejects SQLite so billing records cannot accidentally be stored on the temporary container filesystem. Use an HTTP startup probe on `/api/health` and instance-based billing so password-reset email tasks have CPU time after the HTTP response. Keep the service at one instance until login, signup, voice and export rate limits use shared storage. Use HTTPS, configure `APP_ENV=production`, and supply all SMTP settings and API keys through environment variables or Secret Manager. Verify both the PostgreSQL and Docker CI jobs before deploying a new image.

### Automatic production deployment

The GitHub Actions workflow `.github/workflows/ci.yml` runs SQLite and PostgreSQL tests, frontend lint and build, and the Docker build for each push and pull request. A successful push to `main` publishes that Docker image to `asia-south1-docker.pkg.dev/quicknote-production/quicknote-repo/quicknote` using the commit SHA, deploys its digest to the existing `quicknote` Cloud Run service, and verifies `/api/health`. Deployments are serialized and superseded main commits skip publishing. Cloud Run retains its configured environment, Secret Manager bindings, service identity, and Cloud SQL connection when the image changes.

GitHub authenticates through the `quicknote-github` workload identity pool and `github-main` provider, using the `quicknote-deployer` service account. It has Artifact Registry Writer on `quicknote-repo`, Cloud Run Developer on `quicknote`, and Service Account User on the runtime service account. Federation is restricted to this repository's main-branch push workflow using numeric repository and owner IDs. No service account key or application credentials are stored in GitHub. If a deployment fails, inspect the GitHub Actions run and the Cloud Run revision logs. Previous revisions are available in Cloud Run for rollback; database migrations must remain compatible with any revision used for rollback.

Before going live:

- Serve over **HTTPS**, using the platform's TLS or a proxy such as Caddy or nginx in front of port 8000. Passwords and tokens must not travel in plain HTTP.
- Anyone who can open the site can create a store. Set `SIGNUP_ENABLED=false` to stop that, for example while you add stores by invitation. Sign-ups are limited to 5 an hour from one address.
- Create your first platform admin with `python manage.py create-admin` (see [Platform admin](#platform-admin-admin)).
- Set up backups (below).
- `GET /api/health` returns `{"status":"ok"}` when the app can reach the database. Point the platform's health check at it.

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite in `backend/` (`/data` in Docker) | `postgresql://user:pass@host:5432/db` for hosting |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API from elsewhere |
| `SIGNUP_ENABLED` | `true` | `false` stops new stores being created from the sign-in page |
| `TRIAL_PLAN`, `TRIAL_DAYS` | `pro`, `14` | The plan and length of a new store's free trial (`0` days: no trial) |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | | Online payment for plans (see Plans and payments) |
| `FRONTEND_DIST` | `../frontend/dist` | Built frontend to serve; skipped if the folder is missing |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | | Voice entry (tried first) |
| `GROQ_API_KEY`, `GROQ_AUDIO_MODEL` | | Voice entry fallback (Whisper) |
| `COMPANY_NAME`, `SUPPORT_EMAIL`, `SUPPORT_PHONE`, `COMPANY_ADDRESS`, `LEGAL_JURISDICTION` | | Shown on the terms, privacy and refund pages and in Settings |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | | Email for password reset codes. Use authenticated SMTP with TLS (587/starttls or 465/ssl). Without `SMTP_HOST`, email delivery is disabled in production. |
| `APP_ENV` | development | Set to `production` on hosted deployments. Cloud Run is also detected automatically, and recovery codes are never logged in production. |
| `SENTRY_DSN` | | Sends server errors to Sentry (needs `sentry-sdk`, in requirements.txt) |
| `CSP` | on | `off` drops the Content-Security-Policy header |
| `BACKUP_KEEP_DAYS` | `14` | Docker `backup` service: days of nightly dumps to keep in `./backups` |

### Gmail or Google Workspace email

Enable 2-Step Verification on the sender account and create an [App Password](https://support.google.com/accounts/answer/185833) if the account policy allows it. Configure these settings in Cloud Run, using Secret Manager for the App Password.

```dotenv
APP_ENV=production
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USERNAME=your-sender@example.com
SMTP_FROM=QuickNote <your-sender@example.com>
# SMTP_PASSWORD is supplied by Secret Manager
```

After deployment, set a recovery email on a test store owner and use **Forgot password?** on the sign-in page. Confirm that the email arrives, the code can reset the password, and the account can sign in with the new password.

### Database changes

The schema is managed with [Alembic](https://alembic.sqlalchemy.org/). The app applies any pending migrations when it starts. PostgreSQL migrations acquire a transaction-scoped advisory lock to serialize schema upgrades across instances. A database made before migrations existed is recognised and brought up to date. After changing `tables.py`, write a migration and check it:

```bash
cd backend
alembic revision --autogenerate -m "add hsn code to products"   # then read and fix the generated file
alembic upgrade head
```

Every table that belongs to a store must mix in `StoreScoped`. A test fails if the migrations and `tables.py` disagree.

Run one app process while it starts up, so two processes don't migrate at once. Extra workers can start once it is running.

## Backups

```bash
cd backend
python backup.py /path/to/backups --keep 30
```

With SQLite this takes a consistent copy while the shop keeps billing. With PostgreSQL it runs `pg_dump`, so the PostgreSQL client tools must be installed. Hosted databases usually include their own daily backups as well. Run the script daily from cron and copy the folder off the server. Backups contain customer phone numbers, so keep them private.

With Docker Compose, the `backup` service runs `pg_dump` every night into `./backups` and keeps `BACKUP_KEEP_DAYS` days. Copy that folder off the server too.

Restore SQLite by stopping the app and copying the backup over the database file. Restore PostgreSQL with `pg_restore --clean -d "$DATABASE_URL" quicknote-….dump`.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest                                                    # against a temporary SQLite database
TEST_DATABASE_URL=postgresql://… pytest                   # against PostgreSQL (the database is wiped)

cd ../frontend
npm run lint && npm run build
```

GitHub Actions (`.github/workflows/ci.yml`) runs the tests on SQLite and PostgreSQL, the frontend lint and build, and the Docker build on every push and pull request.

The API tests cover sign-up, sign-in and lockout, plans (trial, grace, falling back to Free, limits, paying again, switching with carried-over days, Razorpay signatures and the webhook, manual payments), the platform admin console (separate sign-ins, suspending, password resets, notes), keeping stores apart (one store can't read, change or bill another store's rows, even by id), suspended stores, roles, product and category rules, GST, discount and rounding, payments and change, stock movements, report totals, CSV import and export, settings and the activity log, GST invoice numbers and GSTIN checks, returns and credit notes, the GSTR-1 report, shifts and cash counts, khata limits and collections, the data export and rate limits, and password reset codes (one use, expiry, tries, limits, same answer for unknown accounts).
