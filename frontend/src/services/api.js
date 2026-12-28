// API client. All money values are integer paise (₹1 = 100).

const API_BASE = '/api';
const TOKEN_KEY = 'quicknote-token';

const STORE_KEY = 'quicknote-store';

export const session = {
  token: () => localStorage.getItem(TOKEN_KEY) || '',
  set: (token) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

const ADMIN_TOKEN_KEY = 'quicknote-admin-token';

/** Platform admins sign in separately; their token is only sent to /api/admin. */
export const adminSession = {
  token: () => localStorage.getItem(ADMIN_TOKEN_KEY) || '',
  set: (token) => localStorage.setItem(ADMIN_TOKEN_KEY, token),
  clear: () => localStorage.removeItem(ADMIN_TOKEN_KEY),
};

/** The store this device signs in to, so staff don't retype the store code. Kept after signing out. */
export const rememberedStore = {
  get: () => {
    try {
      return JSON.parse(localStorage.getItem(STORE_KEY)) || null;
    } catch {
      return null;
    }
  },
  set: (code, name) => localStorage.setItem(STORE_KEY, JSON.stringify({ code, name })),
  forget: () => localStorage.removeItem(STORE_KEY),
};

/** Raised for any failed request; status is the HTTP status (0 for network errors). */
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};
let onAdminUnauthorized = () => {};
/** The app registers a handler that returns to the sign-in screen when a session ends. */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}
export function setAdminUnauthorizedHandler(handler) {
  onAdminUnauthorized = handler;
}

function errorMessage(body, status) {
  const detail = body?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = detail[0].loc?.slice(-1)[0];
    return field ? `${String(field).replaceAll('_', ' ')}: ${detail[0].msg}` : detail[0].msg;
  }
  return `Request failed (${status})`;
}

async function request(path, { method = 'GET', body, raw, headers = {}, admin = false, blob = false } = {}) {
  const init = { method, headers: { ...headers } };
  const token = (admin ? adminSession : session).token();
  if (token) init.headers.Authorization = `Bearer ${token}`;
  if (raw !== undefined) {
    init.body = raw;
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new ApiError('Cannot reach the server. Check the connection.', 0);
  }
  if (res.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/admin/login')) {
    if (admin) {
      adminSession.clear();
      onAdminUnauthorized();
    } else {
      session.clear();
      onUnauthorized();
    }
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(errorMessage(data, res.status), res.status);
  }
  if (res.status === 204) return null;
  if (blob) return { blob: await res.blob(), filename: /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')?.[1] };
  const type = res.headers.get('content-type') || '';
  return type.includes('application/json') ? res.json() : res.text();
}

const query = (params) => {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
};
const tz = () => new Date().getTimezoneOffset();

export const api = {
  // Auth & staff
  status: () => request('/auth/status'),
  service: () => request('/service'),
  exportAll: () => request('/export', { blob: true }),
  signup: (data) => request('/auth/signup', { method: 'POST', body: data }),
  login: (store_code, username, password) => request('/auth/login', { method: 'POST', body: { store_code, username, password } }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  me: () => request('/auth/me'),
  changePassword: (current_password, new_password) => request('/auth/password', { method: 'POST', body: { current_password, new_password } }),
  setRecoveryEmail: (email, password) => request('/auth/email', { method: 'PUT', body: { email, password } }),
  forgotPassword: (store_code, username) => request('/auth/forgot', { method: 'POST', body: { store_code, username } }),
  resetPassword: (store_code, username, code, new_password) => request('/auth/reset', { method: 'POST', body: { store_code, username, code, new_password } }),
  users: () => request('/users'),
  createUser: (data) => request('/users', { method: 'POST', body: data }),
  updateUser: (id, data) => request(`/users/${id}`, { method: 'PATCH', body: data }),
  settings: () => request('/settings'),
  saveSettings: (data) => request('/settings', { method: 'PUT', body: data }),
  setupProgress: () => request('/setup-progress'),
  audit: (limit = 200) => request(`/audit${query({ limit })}`),
  subscription: () => request('/subscription'),
  checkout: (plan_id, billing_period) => request('/subscription/checkout', { method: 'POST', body: { plan_id, billing_period } }),
  confirmPayment: (response) => request('/subscription/confirm', { method: 'POST', body: response }),

  // Catalogue & stock
  categories: () => request('/categories'),
  addCategory: (name) => request('/categories', { method: 'POST', body: { name } }),
  renameCategory: (id, name) => request(`/categories/${id}`, { method: 'PATCH', body: { name } }),
  deleteCategory: (id) => request(`/categories/${id}`, { method: 'DELETE' }),
  products: (params = {}) => request(`/products${query(params)}`),
  productByBarcode: (barcode) => request(`/products/barcode/${encodeURIComponent(barcode)}`),
  frequentProducts: () => request('/products/frequent'),
  createProduct: (data) => request('/products', { method: 'POST', body: data }),
  updateProduct: (id, data) => request(`/products/${id}`, { method: 'PUT', body: data }),
  deleteProduct: (id) => request(`/products/${id}`, { method: 'DELETE' }),
  uploadProductImage: (id, blob) => request(`/products/${id}/image`, { method: 'PUT', raw: blob, headers: { 'Content-Type': blob.type } }),
  deleteProductImage: (id) => request(`/products/${id}/image`, { method: 'DELETE' }),
  exportProducts: () => request('/products/export.csv'),
  importProducts: (csvText) => request('/products/import', { method: 'POST', raw: csvText, headers: { 'Content-Type': 'text/csv' } }),
  adjustStock: (data) => request('/inventory/adjust', { method: 'POST', body: data }),
  movements: (params = {}) => request(`/inventory/movements${query(params)}`),

  // Billing
  quote: (draft) => request('/bills/quote', { method: 'POST', body: draft }),
  createBill: (bill) => request('/bills', { method: 'POST', body: bill }),
  openOrders: () => request('/open-orders'),
  openOrder: (id) => request(`/open-orders/${id}`),
  createOpenOrder: (order) => request('/open-orders', { method: 'POST', body: order }),
  updateOpenOrder: (id, order) => request(`/open-orders/${id}`, { method: 'PUT', body: order }),
  cancelOpenOrder: (id) => request(`/open-orders/${id}`, { method: 'DELETE' }),
  bills: ({ start, end, q, status }) => request(`/bills${query({ start, end, q, status, tz_offset: tz() })}`),
  bill: (id) => request(`/bills/${id}`),
  returnItems: (billId, data) => request(`/bills/${billId}/returns`, { method: 'POST', body: data }),
  creditNotes: (start, end) => request(`/credit-notes${query({ start, end, tz_offset: tz() })}`),
  creditNote: (id) => request(`/credit-notes/${id}`),
  currentShift: () => request('/shifts/current'),
  openShift: (opening_cash) => request('/shifts/open', { method: 'POST', body: { opening_cash } }),
  closeShift: (id, counted_cash, note) => request(`/shifts/${id}/close`, { method: 'POST', body: { counted_cash, note } }),
  shifts: (start, end) => request(`/shifts${query({ start, end, tz_offset: tz() })}`),
  gstReport: (start, end) => request(`/reports/gst${query({ start, end })}`),
  customers: (q = '', owing = false) => request(`/customers${query({ q, owing: owing || undefined })}`),
  collectPayment: (id, data) => request(`/customers/${id}/payments`, { method: 'POST', body: data }),
  customerLedger: (id) => request(`/customers/${id}/ledger`),
  addCustomer: (data) => request('/customers', { method: 'POST', body: data }),
  updateCustomer: (id, data) => request(`/customers/${id}`, { method: 'PATCH', body: data }),
  report: (start, end) => request(`/reports/summary${query({ start, end, tz_offset: tz() })}`),

  transcribe: (audioBlob) => {
    const form = new FormData();
    const extensions = { 'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'video/mp4': 'mp4', 'audio/wav': 'wav' };
    form.append('file', audioBlob, `recording.${extensions[audioBlob.type.split(';')[0]] || 'webm'}`);
    return request('/transcribe', { method: 'POST', raw: form });
  },
};

/** Platform admin: every store on the service. */
const admin = (path, options = {}) => request(`/admin${path}`, { ...options, admin: true });
export const adminApi = {
  login: (username, password) => admin('/login', { method: 'POST', body: { username, password } }),
  logout: () => admin('/logout', { method: 'POST' }),
  me: () => admin('/me'),
  forgotPassword: (username) => admin('/forgot', { method: 'POST', body: { username } }),
  resetOwnPassword: (username, code, new_password) => admin('/reset', { method: 'POST', body: { username, code, new_password } }),
  overview: () => admin('/overview'),
  stores: (params = {}) => admin(`/stores${query(params)}`),
  store: (id) => admin(`/stores/${id}`),
  saveNotes: (id, notes) => admin(`/stores/${id}/notes`, { method: 'PUT', body: { notes } }),
  suspend: (id, reason) => admin(`/stores/${id}/suspend`, { method: 'POST', body: { reason } }),
  reactivate: (id) => admin(`/stores/${id}/reactivate`, { method: 'POST' }),
  resetPassword: (storeId, userId) => admin(`/stores/${storeId}/users/${userId}/reset-password`, { method: 'POST' }),
  audit: (params = {}) => admin(`/audit${query(params)}`),
  recordPayment: (id, data) => admin(`/stores/${id}/payments`, { method: 'POST', body: data }),
  setPlan: (id, data) => admin(`/stores/${id}/plan`, { method: 'PUT', body: data }),
  payments: () => admin('/payments'),
  plans: () => admin('/plans'),
  createPlan: (data) => admin('/plans', { method: 'POST', body: data }),
  updatePlan: (id, data) => admin(`/plans/${id}`, { method: 'PUT', body: data }),
};
