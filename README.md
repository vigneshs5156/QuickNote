# QuickNote

Billing software for a supermarket or grocery store. A cashier scans barcodes, types product names or speaks the order. The server prices the bill from the product list, works out GST, takes cash, UPI or card payments and prints an 80 mm receipt. The owner gets a dashboard with sales, profit and GST, plus stock control and staff accounts.

[REQUIREMENTS.md](REQUIREMENTS.md) lists everything a store owner asked for. Phase 1 is built; phases 2 and 3 are planned.

## What it does

| Area | Features |
|---|---|
| **Billing** (`#/pos`) | Barcode scan, name search, `3*atta` adds three, voice entry. Items sold by the piece or by weight. Bill discount as an amount or %, with a limit for cashiers. Rounding to the rupee. Cash with change, UPI, card or split payment. Customer phone. Hold and resume bills. 80 mm receipt. Keyboard shortcuts: F2 search, F4 pay, F8 hold. |
| **Bills** | Search and filter, reprint, cancel with a reason (manager), CSV export. |
| **Dashboard** | Sales, profit, margin, bills and average bill compared with the previous period. Trend chart, peak hours, top products, categories, payment methods, cashiers, GST by rate. CSV export. |
| **Products** | Barcode, category, unit, MRP, price, cost, GST rate, reorder level. CSV import and export. Products that have been sold are hidden rather than deleted. |
| **Stock** | Updated automatically on every sale and cancellation. Goods received, damaged and count corrections, each with a note. Full history and a low-stock list. |
| **Customers** | Built from phone numbers on bills: visits, total spent, last visit. |
| **Staff** | Owner, manager and cashier roles. Activity log of voids, large discounts, price, stock and user changes. Lockout after repeated wrong passwords. |

### Roles

| | Cashier | Manager | Owner |
|---|---|---|---|
| Billing, today's and yesterday's bills | ✓ | ✓ | ✓ |
| Cancel bills, all bills, dashboard, products, stock, customers | | ✓ | ✓ |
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
- Sign-in uses a bearer token. The server stores only the token's SHA-256 hash, and sessions expire after 7 days. Passwords are hashed with scrypt.

```
backend/
  main.py           app, security headers, health check, serves the built frontend
  database.py       engine; DATABASE_URL picks SQLite or PostgreSQL
  tables.py         database tables
  models.py         API request and response shapes
  routers/          auth.py (sign-in, staff, settings) · catalog.py (products, stock) · sales.py (bills, reports, voice)
  services/         billing, catalog, reports, security, setup (creates tables, imports old data)
                    extraction, transcription, matching (voice entry)
  backup.py         database backup script
  tests/            API tests (pytest)
frontend/src/
  pages/            Pos, Bills, Dashboard, Products, Inventory, Customers, Staff, Settings, SignIn
  components/       Receipt, PaymentDialog, BillDialog, BarChart, AudioRecorder, ui/
  lib/              formatting, data loading, app context
  services/api.js   every API call
```

## Run it locally

You need Python 3.11+ and Node 20+.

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

On first visit the app shows **Set up your store**. Create the owner account there, then fill in the store details (name, address, GSTIN, receipt footer) under Settings. Add staff under Staff.

Managers and owners can add products from the Products page or straight from the billing screen (the **New product** tile, or **Add it as a new product** when a search or barcode finds nothing). Each product can have a photo, taken with the tablet camera or picked from the gallery. Photos are shrunk to about 640px in the browser and stored in the database, so they are included in backups. Photo URLs are public, because `<img>` tags can't send the sign-in token.

Without `DATABASE_URL` the data lives in `backend/orders.sqlite3`. Menus and orders from the earlier voice-ordering version are imported into products and bills automatically on first start. The old tables are kept as `legacy_menu_items` and `legacy_orders`.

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

**On a platform** (Render, Railway, Fly.io and similar): deploy the Dockerfile and attach a managed PostgreSQL database. Set `DATABASE_URL` to its connection string; `postgres://` URLs are accepted. The app listens on `$PORT` when the platform sets it.

Before going live:

- Serve over **HTTPS**, using the platform's TLS or a proxy such as Caddy or nginx in front of port 8000. Passwords and tokens must not travel in plain HTTP.
- Visit the site straight away and create the owner account. Until then, anyone who opens it can.
- Set up backups (below).
- `GET /api/health` returns `{"status":"ok"}` when the app can reach the database. Point the platform's health check at it.

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite in `backend/` (`/data` in Docker) | `postgresql://user:pass@host:5432/db` for hosting |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API from elsewhere |
| `FRONTEND_DIST` | `../frontend/dist` | Built frontend to serve; skipped if the folder is missing |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | | Voice entry (tried first) |
| `GROQ_API_KEY`, `GROQ_AUDIO_MODEL` | | Voice entry fallback (Whisper) |

Tables are created on start-up. There are no migrations yet. Adding a column to an existing database will need Alembic or a manual `ALTER TABLE`.

## Backups

```bash
cd backend
python backup.py /path/to/backups --keep 30
```

With SQLite this takes a consistent copy while the shop keeps billing. With PostgreSQL it runs `pg_dump`, so the PostgreSQL client tools must be installed. Hosted databases usually include their own daily backups as well. Run the script daily from cron and copy the folder off the server. Backups contain customer phone numbers, so keep them private.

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

The API tests cover sign-in and lockout, roles, product and category rules, GST, discount and rounding, payments and change, stock movements, voids, report totals, CSV import and export, settings and the activity log.
