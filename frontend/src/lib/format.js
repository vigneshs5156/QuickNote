// Money from the API is integer paise (₹1 = 100).
const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2 });
const rupeesWhole = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const count = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 });

/** ₹1,234.50 */
export const formatMoney = (paise) => rupees.format(paise / 100);
/** ₹1,235 — for headline figures where paise are noise. */
export const formatMoneyWhole = (paise) => rupeesWhole.format(paise / 100);
export const formatCount = (value) => count.format(value);
export const formatPercent = (value) => `${value.toFixed(1)}%`;

/** "2", "0.75 kg", "3 pack" */
export function formatQuantity(quantity, unit) {
  return unit === 'pcs' ? count.format(quantity) : `${count.format(quantity)} ${unit}`;
}

/** Rupee text from an input ("12.5") to paise (1250); null when blank or invalid. */
export function toPaise(text) {
  const value = String(text ?? '').trim().replace(/[₹,]/g, '');
  if (!value || !/^\d+(\.\d{0,2})?$/.test(value)) return null;
  return Math.round(Number(value) * 100);
}

/** Paise to an input value: 1250 → "12.50", null → "". */
export const toRupeeText = (paise) => (paise === null || paise === undefined ? '' : (paise / 100).toFixed(2));

/** Compact axis label from paise: ₹1.2K, ₹3.4L, ₹1.1Cr. */
export function formatMoneyShort(paise) {
  const value = paise / 100;
  const abs = Math.abs(value);
  const sign = value < 0 ? '−' : '';
  if (abs >= 1e7) return `${sign}₹${+(abs / 1e7).toFixed(1)}Cr`;
  if (abs >= 1e5) return `${sign}₹${+(abs / 1e5).toFixed(1)}L`;
  if (abs >= 1e3) return `${sign}₹${+(abs / 1e3).toFixed(1)}K`;
  return `${sign}₹${+abs.toFixed(abs < 10 ? 2 : 0)}`;
}

const pad = (number) => String(number).padStart(2, '0');

/** Local calendar date as YYYY-MM-DD. */
export function isoDate(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** Parse YYYY-MM-DD as a local date (not UTC midnight). */
export function parseIsoDate(value) {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(year, month - 1, day);
}

function addDays(date, days) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

export const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'yesterday', label: 'Yesterday' },
  { id: '7d', label: 'Last 7 days' },
  { id: '30d', label: 'Last 30 days' },
  { id: 'month', label: 'This month' },
  { id: 'custom', label: 'Custom' },
];

export function periodRange(id, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  switch (id) {
    case 'yesterday': { const day = addDays(today, -1); return [isoDate(day), isoDate(day)]; }
    case '7d': return [isoDate(addDays(today, -6)), isoDate(today)];
    case '30d': return [isoDate(addDays(today, -29)), isoDate(today)];
    case 'month': return [isoDate(new Date(today.getFullYear(), today.getMonth(), 1)), isoDate(today)];
    default: return [isoDate(today), isoDate(today)];
  }
}

const dayFormat = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' });
const longDayFormat = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
const timeFormat = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' });

export const formatDay = (iso) => dayFormat.format(parseIsoDate(iso));
export const formatLongDay = (iso) => longDayFormat.format(parseIsoDate(iso));
/** Accepts a Date or an ISO timestamp from the API. */
export const formatTime = (value) => timeFormat.format(new Date(value));
export const formatDateTime = (value) => `${dayFormat.format(new Date(value))}, ${formatTime(value)}`;

export function formatHour(hour) {
  const value = Number(hour);
  const suffix = value < 12 ? 'am' : 'pm';
  return `${value % 12 || 12}${suffix}`;
}

export function rangeLabel(start, end) {
  if (start === end) return formatLongDay(start);
  return `${formatDay(start)} – ${formatLongDay(end)}`;
}

export function rangeLength(start, end) {
  return Math.round((parseIsoDate(end) - parseIsoDate(start)) / 86_400_000) + 1;
}

/** Download rows (first row = header) as a CSV file that opens cleanly in Excel. */
export function downloadCsv(filename, rows) {
  const escape = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`;
  downloadText(filename, rows.map((row) => row.map(escape).join(',')).join('\r\n'));
}

export function downloadText(filename, text) {
  const body = text.startsWith('\uFEFF') ? text : `\uFEFF${text}`;
  const url = URL.createObjectURL(new Blob([body], { type: 'text/csv;charset=utf-8' }));
  const link = Object.assign(document.createElement('a'), { href: url, download: filename });
  link.click();
  URL.revokeObjectURL(url);
}

export const paymentLabel = { cash: 'Cash', upi: 'UPI', card: 'Card', credit: 'Khata' };
export const roleLabel = { owner: 'Owner', manager: 'Manager', cashier: 'Cashier' };

/** Margin % on the GST-exclusive price, or null when price or cost is missing. */
export function margin(price, cost, gstRate) {
  if (price === null || cost === null || !price) return null;
  const net = price / (1 + gstRate / 100);
  return ((net - cost) / net) * 100;
}

/** 27 Dec 2026 */
export const formatDate = (value) => new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

export const planStateLabel = { trial: 'Trial', paid: 'Paid', grace: 'Payment due', free: 'Free' };
export const periodLabel = { monthly: 'month', yearly: 'year' };
/** A plan limit: null means no limit. */
export const formatLimit = (value) => (value == null ? 'Unlimited' : count.format(value));
export const paymentMethodLabel = { online: 'Online (Razorpay)', cash: 'Cash', bank: 'Bank transfer', upi: 'UPI', cheque: 'Cheque' };
