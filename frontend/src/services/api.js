// API client. All money values are integer paise (₹1 = 100).

const API_BASE = '/api';
const TOKEN_KEY = 'quicknote-token';

export const session = {
  token: () => localStorage.getItem(TOKEN_KEY) || '',
  set: (token) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

/** Raised for any failed request; status is the HTTP status (0 for network errors). */
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};
/** The app registers a handler that returns to the sign-in screen when a session ends. */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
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

async function request(path, { method = 'GET', body, raw, headers = {} } = {}) {
  const init = { method, headers: { ...headers } };
  const token = session.token();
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
  if (res.status === 401 && !path.startsWith('/auth/login')) {
    session.clear();
    onUnauthorized();
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(errorMessage(data, res.status), res.status);
  }
  if (res.status === 204) return null;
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
  setup: (data) => request('/auth/setup', { method: 'POST', body: data }),
  login: (username, password) => request('/auth/login', { method: 'POST', body: { username, password } }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  me: () => request('/auth/me'),
  changePassword: (current_password, new_password) => request('/auth/password', { method: 'POST', body: { current_password, new_password } }),
  users: () => request('/users'),
  createUser: (data) => request('/users', { method: 'POST', body: data }),
  updateUser: (id, data) => request(`/users/${id}`, { method: 'PATCH', body: data }),
  settings: () => request('/settings'),
  saveSettings: (data) => request('/settings', { method: 'PUT', body: data }),
  audit: (limit = 200) => request(`/audit${query({ limit })}`),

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
  bills: ({ start, end, q, status }) => request(`/bills${query({ start, end, q, status, tz_offset: tz() })}`),
  bill: (id) => request(`/bills/${id}`),
  voidBill: (id, reason) => request(`/bills/${id}/void`, { method: 'POST', body: { reason } }),
  customers: (q = '') => request(`/customers${query({ q })}`),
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
