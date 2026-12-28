# QuickNote — Supermarket billing requirements

What a supermarket owner needs from the billing system, in order of priority.

- **Phase 1:** must have before going live on a hosted server. Built in this release.
- **Phase 2:** next release.
- **Phase 3:** later, as the business grows.

## 1. Billing counter (POS)

| # | Requirement | Phase |
|---|---|---|
| 1.1 | Add items by scanning a barcode, typing a name or code, or speaking ("two Amul butter, one Tata salt") | 1 |
| 1.2 | Sell by piece or by weight/volume (kg, g, litre, ml) with decimal quantities | 1 |
| 1.3 | Prices come from the product master, never typed by the cashier | 1 |
| 1.4 | Bill discount as an amount or a percentage, with a limit for cashiers set by the owner | 1 |
| 1.5 | GST worked out per item from its rate (prices include GST), shown on the bill | 1 |
| 1.6 | Round the bill to the nearest rupee, showing the round-off | 1 |
| 1.7 | Payment by cash, UPI or card, or split across them; calculate change for cash | 1 |
| 1.8 | Attach a customer by phone number (optional) | 1 |
| 1.9 | Print an 80 mm thermal receipt with store name, address, GSTIN, items, GST and footer | 1 |
| 1.10 | Reprint any bill | 1 |
| 1.11 | A bill is final once it is paid: no one, including the owner, can cancel it | 1 |
| 1.12 | Keyboard-first: scanner input always goes to the search box; Enter adds; shortcut to pay | 1 |
| 1.13 | Hold a bill and resume it later (customer forgot an item) | 1 |
| 1.14 | Partial returns against an earlier bill, with a numbered credit note (refund in cash, UPI, card or to khata) | 2 — built |
| 1.15 | Line-level discounts and offers (buy 2 get 1, combo price) | 2 |
| 1.16 | Send the bill on WhatsApp or SMS | 2 — WhatsApp share link built; SMS not built |
| 1.17 | Keep billing when the internet drops, and sync later | 3 — the app installs and opens offline with a banner; billing still needs the server |
| 1.18 | Weighing-scale and cash-drawer integration | 3 |
| 1.19 | GST tax invoice: invoice number per financial year (`PREFIX/26-27/N`), HSN per line, buyer GSTIN and name for B2B | 2 — built |
| 1.20 | Open orders for food shops: customers order, eat and order more, then pay once. Saved under a table or customer name, shared by every device in the store, paid as one normal bill | 2 — built |

## 2. Products and stock

| # | Requirement | Phase |
|---|---|---|
| 2.1 | Product master: name, barcode, category, unit, MRP, selling price, cost price, GST rate | 1 |
| 2.2 | Categories (Dairy, Staples, Snacks…) | 1 |
| 2.3 | Stock goes down automatically on each sale | 1 |
| 2.4 | Stock adjustments: goods received, damaged/expired, count correction, each with a note | 1 |
| 2.5 | Full stock history per product (who changed what, when, why) | 1 |
| 2.6 | Reorder level per product and a low-stock list | 1 |
| 2.7 | Bulk import and export of products as CSV (Excel) | 1 |
| 2.8 | Hide a product without deleting it | 1 |
| 2.13 | HSN code per product, in the product form and CSV | 2 — built |
| 2.9 | Suppliers, purchase entries and supplier dues | 2 |
| 2.10 | Batch and expiry tracking, near-expiry alerts | 2 |
| 2.11 | Print barcode labels for loose items | 2 |
| 2.12 | Stock valuation and dead-stock report | 2 |

## 3. Customers

| # | Requirement | Phase |
|---|---|---|
| 3.1 | Customer list from phone numbers on bills: visits, total spent, last visit | 1 |
| 3.2 | Loyalty points | 2 |
| 3.3 | Credit (khata) with payment collection and reminders | 2 — built |

## 4. Staff and security

| # | Requirement | Phase |
|---|---|---|
| 4.1 | Each person logs in with their own username and password | 1 |
| 4.2 | Roles: owner (everything), manager (reports, products, stock), cashier (billing only, no cost or profit) | 1 |
| 4.3 | Owner adds staff, changes roles, resets passwords, disables accounts | 1 |
| 4.4 | Every bill records the cashier; sales per cashier in reports | 1 |
| 4.5 | Audit log of sensitive actions (big discounts, price and stock changes, user changes) | 1 |
| 4.6 | Lock out repeated wrong passwords | 1 |
| 4.7 | Shift open/close with cash drawer count and difference | 2 — built |
| 4.8 | Rate limits on sign-in, voice entry and data export | 2 — built |
| 4.9 | Forgotten password: owners and platform admins reset it with a 6-digit code sent to their recovery email | 2 — built |

## 5. Reports

| # | Requirement | Phase |
|---|---|---|
| 5.1 | Dashboard: sales, gross profit, margin, bills, average bill, items sold, compared with the previous period | 1 |
| 5.2 | Sales by day/hour, top products, peak hours | 1 |
| 5.3 | Sales by payment method (cash/UPI/card), to match the drawer and bank | 1 |
| 5.4 | Sales by category and by cashier | 1 |
| 5.5 | GST summary by rate (taxable value and tax) for filing | 1 |
| 5.6 | Discounts given, plus any bills cancelled before cancelling was removed | 1 |
| 5.7 | Export bills and reports to CSV | 1 |
| 5.8 | Accounting export (Tally) and GST e-invoicing | 3 |
| 5.9 | GSTR-1 summary: B2B invoices, B2C by rate, credit notes, HSN summary, document series, with CSV downloads | 2 — built |
| 5.10 | All reports net of returns, counted on the credit note date | 2 — built |

## 6. Store setup and hosting

| # | Requirement | Phase |
|---|---|---|
| 6.1 | Store details: name, address, phone, GSTIN, receipt footer | 1 |
| 6.2 | Runs on a hosted server with PostgreSQL; SQLite for local use | 1 |
| 6.3 | One deployable unit (Docker) that serves the app and API | 1 |
| 6.4 | Health check, backups, configurable allowed origins | 1 |
| 6.5 | Multiple branches with central reporting | 3 |
| 6.6 | Many stores in one installation, each seeing only its own data; stores sign up themselves and sign in with a store code | 1 |
| 6.7 | Bill numbers that run without gaps within each store | 1 |
| 6.8 | Database migrations, so upgrades never need manual SQL | 1 |
| 6.9 | Platform admin: list stores, see their activity, suspend and reactivate them, reset a locked-out owner's password | 1 |
| 6.10 | Subscription plans with limits, a free trial, online payment (Razorpay) and payments recorded by hand | 1 |
| 6.11 | GST tax invoices for subscription payments, automatic renewal (Razorpay subscriptions / UPI AutoPay) | 2 |
| 6.12 | Owner can download all the store's data as a ZIP of CSVs | 2 — built |
| 6.13 | Terms, privacy and refund pages; company and support details from settings | 2 — built (templates: have a lawyer review) |
| 6.14 | Error tracking (Sentry), request IDs, security headers (HSTS, CSP), nightly database backups in Docker, CI | 2 — built |
| 6.15 | Getting-started checklist for new store owners | 2 — built |
