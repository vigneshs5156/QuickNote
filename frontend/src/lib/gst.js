// GST helpers for forms: the same checks the server makes, so mistakes show before saving.

const CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ';
const GSTIN = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

/** True for a well-formed GSTIN whose last character is the right check digit. */
export function isValidGstin(value) {
  const gstin = String(value || '').trim().toUpperCase();
  if (!GSTIN.test(gstin)) return false;
  let total = 0;
  for (let index = 0; index < 14; index += 1) {
    const product = CHARS.indexOf(gstin[index]) * (index % 2 ? 2 : 1);
    total += Math.floor(product / 36) + (product % 36);
  }
  return CHARS[(36 - (total % 36)) % 36] === gstin[14];
}

/** HSN (goods) or SAC (services): 4, 6 or 8 digits. */
export const isValidHsn = (value) => /^[0-9]{4}([0-9]{2}){0,2}$/.test(String(value || '').trim());

/** CGST and SGST halves of an intra-state tax amount (paise). */
export function splitTax(tax) {
  const cgst = Math.floor(tax / 2);
  return [cgst, tax - cgst];
}

/** Save a { blob, filename } download from the API. */
export function saveBlob({ blob, filename }, fallbackName) {
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement('a'), { href: url, download: filename || fallbackName });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
