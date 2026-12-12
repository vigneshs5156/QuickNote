/**
 * Shrink a photo from the camera or gallery before upload: phone photos are several MB,
 * a product tile needs about 600px. Returns a WebP (or JPEG where WebP can't be encoded) Blob.
 */
export async function shrinkImage(file, maxSide = 640) {
  if (!file.type.startsWith('image/')) throw new Error('Choose a photo (JPEG, PNG or WebP).');
  const bitmap = await createImageBitmap(file).catch(() => { throw new Error('That photo could not be read. Try another one.'); });
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const context = canvas.getContext('2d');
  context.fillStyle = '#fff'; // transparent PNGs become white, not black, as JPEG
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  const encode = (type) => new Promise((resolve) => canvas.toBlob(resolve, type, 0.85));
  const webp = await encode('image/webp');
  if (webp && webp.type === 'image/webp') return webp;
  return encode('image/jpeg'); // Safari can't encode WebP
}

/** A stable, friendly tint per product name for tiles without a photo. */
export function nameTint(name) {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.codePointAt(0)) | 0;
  return `hsl(${Math.abs(hash) % 360} 70% 92%)`;
}

export function initials(name) {
  return name.split(/\s+/).filter((word) => /\p{L}/u.test(word)).slice(0, 2).map((word) => [...word][0].toUpperCase()).join('') || '?';
}
