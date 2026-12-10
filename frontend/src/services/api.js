const API_BASE = '/api';

/**
 * Fetch the full menu and frequently ordered dishes from the backend.
 * @returns {Promise<{items: Array<{name: string, price: number}>, frequently_ordered: Array<{name: string, price: number}>}>}
 */
export async function fetchMenu() {
  const res = await fetch(`${API_BASE}/menu`);
  if (!res.ok) {
    throw new Error(`Failed to fetch menu (${res.status})`);
  }
  return res.json();
}

/**
 * Upload an audio blob for transcription + item extraction.
 * @param {Blob} audioBlob - The recorded audio blob
 * @returns {Promise<{transcript: string, items: Array<{name: string, quantity: number, price: number, total: number}>}>}
 */
export async function transcribeAudio(audioBlob) {
  const formData = new FormData();
  const extensions = { 'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'video/mp4': 'mp4', 'audio/wav': 'wav' };
  const mimeType = audioBlob.type.split(';')[0];
  formData.append('file', audioBlob, `recording.${extensions[mimeType] || 'webm'}`);

  const res = await fetch(`${API_BASE}/transcribe`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `Transcription failed (${res.status})`);
  }
  return res.json();
}

/**
 * Fetch all submitted orders.
 * @returns {Promise<{orders: Array<{id: number, items: Array, total: number, created_at: string}>}>}
 */
export async function fetchOrders() {
  const res = await fetch(`${API_BASE}/orders`);
  if (!res.ok) {
    throw new Error(`Failed to fetch orders (${res.status})`);
  }
  return res.json();
}

/**
 * Submit a finalized order.
 * @param {Array<{name: string, quantity: number, price: number, total: number}>} items
 * @returns {Promise<{id: number, items: Array, total: number, created_at: string}>}
 */
export async function submitOrder(items) {
  const res = await fetch(`${API_BASE}/orders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items }),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `Failed to submit order (${res.status})`);
  }
  return res.json();
}
