import { useEffect, useRef, useState } from 'react';
import { formatPercent, formatQuantity, margin, toPaise, toRupeeText } from '../lib/format';
import { isValidHsn } from '../lib/gst';
import { initials, nameTint, shrinkImage } from '../lib/image';
import { api } from '../services/api';
import Icon from './Icon';
import Dialog from './ui/Dialog';

const UNITS = [['pcs', 'Piece'], ['pack', 'Pack'], ['kg', 'Kilogram'], ['g', 'Gram'], ['l', 'Litre'], ['ml', 'Millilitre']];
const GST_RATES = [0, 5, 12, 18, 28];

const emptyForm = {
  name: '', barcode: '', category_id: '', unit: 'pcs', mrp: '', price: '', cost: '', gst_rate: '0', hsn_code: '',
  track_stock: true, opening_stock: '', reorder_level: '', active: true,
};

const toForm = (product) => ({
  name: product.name, barcode: product.barcode || '', category_id: product.category_id ? String(product.category_id) : '',
  unit: product.unit, mrp: toRupeeText(product.mrp), price: toRupeeText(product.price), cost: toRupeeText(product.cost),
  gst_rate: String(product.gst_rate), hsn_code: product.hsn_code || '', track_stock: product.track_stock, opening_stock: '',
  reorder_level: product.reorder_level === null ? '' : String(product.reorder_level), active: product.active,
});


/** product: null (closed) | 'new' | a product. initial pre-fills a new product, e.g. { name } from a search that found nothing. */
export default function ProductDialog({ product, categories, initial, onClose, onSaved }) {
  const isNew = product === 'new';
  return (
    <Dialog open={Boolean(product)} title={isNew ? 'Add product' : 'Edit product'} onClose={onClose} wide>
      {product && <ProductForm key={isNew ? 'new' : product.id} product={isNew ? null : product} initial={initial} categories={categories} onCancel={onClose} onSaved={onSaved} />}
    </Dialog>
  );
}

function ProductForm({ product, initial, categories, onCancel, onSaved }) {
  const [form, setForm] = useState(product ? toForm(product) : { ...emptyForm, ...initial });
  // photo: undefined = unchanged, null = remove, Blob = new photo
  const [photo, setPhoto] = useState(undefined);
  const [photoPreview, setPhotoPreview] = useState(product?.image_url || '');
  const photoInput = useRef(null);
  useEffect(() => () => { if (photoPreview.startsWith('blob:')) URL.revokeObjectURL(photoPreview); }, [photoPreview]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (field) => (event) => setForm({ ...form, [field]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });

  const price = toPaise(form.price);
  const cost = toPaise(form.cost);
  const m = margin(price, cost, Number(form.gst_rate));

  async function submit(event) {
    event.preventDefault();
    setError('');
    if (price === null) { setError('Enter the selling price in rupees, e.g. 58 or 58.50.'); return; }
    for (const [field, label] of [['mrp', 'MRP'], ['cost', 'Cost price']]) {
      if (form[field] && toPaise(form[field]) === null) { setError(`${label} must be in rupees, e.g. 45.50.`); return; }
    }
    const hsn = form.hsn_code.trim();
    if (hsn && !isValidHsn(hsn)) { setError('HSN code must be 4, 6 or 8 digits, e.g. 0405 for butter and ghee.'); return; }
    const data = {
      hsn_code: hsn || null,
      name: form.name, barcode: form.barcode.trim() || null, category_id: form.category_id ? Number(form.category_id) : null,
      unit: form.unit, mrp: toPaise(form.mrp), price, cost, gst_rate: Number(form.gst_rate), track_stock: form.track_stock,
      reorder_level: form.reorder_level === '' ? null : Number(form.reorder_level), active: form.active,
    };
    if (!product) data.opening_stock = Number(form.opening_stock) || 0;
    setBusy(true);
    let saved = null;
    try {
      saved = product ? await api.updateProduct(product.id, data) : await api.createProduct(data);
      if (photo) saved = await api.uploadProductImage(saved.id, photo);
      else if (photo === null && product?.image_url) saved = await api.deleteProductImage(saved.id);
      onSaved(saved);
    } catch (err) {
      if (saved && !product) {
        // The product exists; only the photo failed. Don't leave the form open to create it twice.
        window.alert(`${saved.name} was added, but the photo didn't upload: ${err.message} Add it again by editing the product.`);
        onSaved(saved);
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function pickPhoto(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    setError('');
    try {
      const blob = await shrinkImage(file);
      setPhoto(blob);
      setPhotoPreview(URL.createObjectURL(blob));
    } catch (err) {
      setError(err.message);
    }
  }

  async function remove() {
    if (!window.confirm(`Delete ${product.name}? If it was ever sold it is hidden instead, so old bills stay intact.`)) return;
    setBusy(true);
    try {
      await api.deleteProduct(product.id);
      onSaved();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="form-grid" onSubmit={submit}>
      <div className="photo-field span-2">
        <button type="button" className="photo-drop" onClick={() => photoInput.current.click()} aria-label={photoPreview ? 'Change photo' : 'Add a photo'}>
          {photoPreview ? <img src={photoPreview} alt="" /> : <span className="photo-empty"><Icon name="camera" size={26} /><span>Add photo</span></span>}
        </button>
        <div className="photo-help">
          <strong>Product photo</strong>
          <p>Shown on the billing screen so staff can spot items at a glance. Take a picture with the tablet camera or choose one from the gallery.</p>
          <div className="photo-actions">
            <button type="button" className="secondary-button" onClick={() => photoInput.current.click()}><Icon name="image" size={16} /> {photoPreview ? 'Change photo' : 'Choose photo'}</button>
            {photoPreview && <button type="button" className="text-button danger-text" onClick={() => { setPhoto(null); setPhotoPreview(''); }}>Remove</button>}
          </div>
        </div>
        <input ref={photoInput} type="file" accept="image/*" hidden onChange={pickPhoto} />
      </div>
      <label className="field span-2"><span>Product name</span><input required autoFocus maxLength={120} value={form.name} onChange={set('name')} placeholder="e.g. Amul Butter 100g" /></label>
      <label className="field"><span>Barcode (scan into this box)</span><input value={form.barcode} maxLength={64} onChange={set('barcode')} onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }} /></label>
      <label className="field">
        <span>Category</span>
        <select className="select" value={form.category_id} onChange={set('category_id')}>
          <option value="">No category</option>
          {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
        </select>
      </label>
      <label className="field">
        <span>Sold by</span>
        <select className="select" value={form.unit} onChange={set('unit')}>{UNITS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      </label>
      <label className="field">
        <span>GST rate</span>
        <select className="select" value={form.gst_rate} onChange={set('gst_rate')}>
          {[...new Set([...GST_RATES, Number(form.gst_rate)])].map((rate) => <option key={rate} value={rate}>{rate}%</option>)}
        </select>
      </label>
      <label className="field">
        <span>HSN code (for GST invoices)</span>
        <input inputMode="numeric" maxLength={8} value={form.hsn_code} onChange={set('hsn_code')} placeholder="4–8 digits, e.g. 0405" />
      </label>
      <label className="field"><span>MRP (₹, optional)</span><input inputMode="decimal" value={form.mrp} onChange={set('mrp')} /></label>
      <label className="field"><span>Selling price (₹, incl. GST) per {form.unit}</span><input required inputMode="decimal" value={form.price} onChange={set('price')} /></label>
      <label className="field"><span>Cost price (₹, excl. GST)</span><input inputMode="decimal" value={form.cost} onChange={set('cost')} placeholder="Needed for profit" /></label>
      <div className="field margin-preview">
        <span>Margin</span>
        <strong className={m !== null && m < 0 ? 'is-loss' : ''}>{m === null ? '—' : `${formatPercent(m)}${m < 0 ? ' (loss)' : ''}`}</strong>
      </div>
      <label className="switch span-2"><input type="checkbox" checked={form.track_stock} onChange={set('track_stock')} /><span>Track stock for this product</span></label>
      {form.track_stock && (
        <>
          {!product && <label className="field"><span>Opening stock ({form.unit})</span><input inputMode="decimal" value={form.opening_stock} onChange={set('opening_stock')} placeholder="0" /></label>}
          {product && <div className="field"><span>Current stock</span><strong>{formatQuantity(product.stock, product.unit)}</strong><small className="line-meta">Change it under Stock.</small></div>}
          <label className="field"><span>Reorder when stock falls to</span><input inputMode="decimal" value={form.reorder_level} onChange={set('reorder_level')} placeholder="Optional" /></label>
        </>
      )}
      <label className="switch span-2"><input type="checkbox" checked={form.active} onChange={set('active')} /><span>On sale (untick to hide it from billing)</span></label>
      {error && <p className="form-message is-error span-2" role="alert">{error}</p>}
      <div className="dialog-footer is-inline span-2">
        {product && <button type="button" className="secondary-button danger-text" disabled={busy} onClick={remove}>Delete</button>}
        <span className="dialog-spacer" />
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : product ? 'Save changes' : 'Add product'}</button>
      </div>
    </form>
  );
}

/** Product photo, or the product's initials on a soft tint when it has none. */
export function ProductThumb({ product, size }) {
  const style = size ? { width: size, height: size, fontSize: size * 0.36 } : undefined;
  return product.image_url
    ? <img className="product-thumb" src={product.image_url} alt="" loading="lazy" style={style} />
    : <span className="product-thumb is-placeholder" aria-hidden="true" style={{ ...style, background: nameTint(product.name) }}>{initials(product.name)}</span>;
}
