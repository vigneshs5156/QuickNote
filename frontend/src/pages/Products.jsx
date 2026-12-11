import { useRef, useState } from 'react';
import Icon from '../components/Icon';
import Dialog from '../components/ui/Dialog';
import { downloadText, formatMoney, formatPercent, formatQuantity, toPaise, toRupeeText } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const UNITS = [['pcs', 'Piece'], ['pack', 'Pack'], ['kg', 'Kilogram'], ['g', 'Gram'], ['l', 'Litre'], ['ml', 'Millilitre']];
const GST_RATES = [0, 5, 12, 18, 28];

const emptyForm = {
  name: '', barcode: '', category_id: '', unit: 'pcs', mrp: '', price: '', cost: '', gst_rate: '0',
  track_stock: true, opening_stock: '', reorder_level: '', active: true,
};

const toForm = (product) => ({
  name: product.name, barcode: product.barcode || '', category_id: product.category_id ? String(product.category_id) : '',
  unit: product.unit, mrp: toRupeeText(product.mrp), price: toRupeeText(product.price), cost: toRupeeText(product.cost),
  gst_rate: String(product.gst_rate), track_stock: product.track_stock, opening_stock: '',
  reorder_level: product.reorder_level === null ? '' : String(product.reorder_level), active: product.active,
});

function margin(price, cost, gstRate) {
  if (price === null || cost === null || !price) return null;
  const net = price / (1 + gstRate / 100);
  return ((net - cost) / net) * 100;
}

export default function Products() {
  const [search, setSearch] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [showHidden, setShowHidden] = useState(false);
  const [editing, setEditing] = useState(null); // null | 'new' | product
  const [managingCategories, setManagingCategories] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [message, setMessage] = useState(null);
  const fileRef = useRef(null);
  const products = useApi(() => api.products({ q: search.trim(), category_id: categoryId, include_inactive: showHidden, limit: 5000 }), [search, categoryId, showHidden]);
  const categories = useApi(() => api.categories(), []);
  const items = products.data?.items || [];

  async function exportCsv() {
    downloadText('products.csv', await api.exportProducts());
  }

  async function importCsv(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    setMessage(null);
    try {
      const result = await api.importProducts(await file.text());
      setImportResult(result);
      products.reload();
      categories.reload();
    } catch (error) {
      setMessage({ tone: 'error', text: error.message });
    }
  }

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Products</h1>
          <p>Your catalogue: prices, cost, GST and stock levels. Changes apply to the next bill.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="secondary-button" onClick={() => setManagingCategories(true)}>Categories</button>
          <button type="button" className="secondary-button" onClick={() => fileRef.current.click()}><Icon name="upload" size={16} /> Import CSV</button>
          <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={importCsv} />
          <button type="button" className="secondary-button" onClick={exportCsv}><Icon name="download" size={16} /> Export CSV</button>
          <button type="button" className="primary-button" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Add product</button>
        </div>
      </div>
      {message && <p className={`form-message is-${message.tone}`} role="status">{message.text}</p>}
      {importResult && (
        <div className={`admin-alert ${importResult.errors.length ? '' : 'is-success'}`} role="status">
          <Icon name={importResult.errors.length ? 'alert' : 'check'} size={18} />
          <div>
            <p>Imported: {importResult.created} new, {importResult.updated} updated{importResult.errors.length ? `, ${importResult.errors.length} rows skipped` : ''}.</p>
            {importResult.errors.length > 0 && <ul className="import-errors">{importResult.errors.map((line) => <li key={line}>{line}</li>)}</ul>}
          </div>
          <button type="button" className="icon-button" aria-label="Dismiss" onClick={() => setImportResult(null)}><Icon name="close" size={16} /></button>
        </div>
      )}

      <section className="admin-card">
        <div className="admin-card-heading">
          <div><h2>{items.length} {items.length === 1 ? 'product' : 'products'}</h2><p>Select a product to edit it.</p></div>
          <div className="bills-filters">
            <label className="search-box admin-search">
              <Icon name="search" size={18} />
              <span className="visually-hidden">Search products</span>
              <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name or barcode" />
            </label>
            <select className="select" value={categoryId} onChange={(event) => setCategoryId(event.target.value)} aria-label="Category">
              <option value="">All categories</option>
              {(categories.data || []).map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select>
            <label className="switch"><input type="checkbox" checked={showHidden} onChange={(event) => setShowHidden(event.target.checked)} /><span>Show hidden</span></label>
          </div>
        </div>
        {products.loading && !products.data ? <p className="admin-empty" role="status">Loading products…</p> : items.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Product</th><th scope="col">Category</th><th scope="col" className="num">MRP</th><th scope="col" className="num">Price</th>
                  <th scope="col" className="num">Cost</th><th scope="col" className="num">Margin</th><th scope="col" className="num">GST</th><th scope="col" className="num">Stock</th>
                </tr>
              </thead>
              <tbody>
                {items.map((product) => {
                  const m = margin(product.price, product.cost, product.gst_rate);
                  return (
                    <tr key={product.id} className={product.active ? '' : 'is-void-row'}>
                      <td>
                        <button type="button" className="link-button product-link" onClick={() => setEditing(product)}>{product.name}</button>
                        {!product.active && <span className="badge">Hidden</span>}
                        {product.barcode && <small className="line-meta">{product.barcode}</small>}
                      </td>
                      <td>{product.category_name || '—'}</td>
                      <td className="num">{product.mrp ? formatMoney(product.mrp) : '—'}</td>
                      <td className="num">{formatMoney(product.price)}<small className="line-meta">/{product.unit}</small></td>
                      <td className="num">{product.cost === null ? <span className="cost-flag">Not set</span> : formatMoney(product.cost)}</td>
                      <td className={`num ${m !== null && m < 0 ? 'is-loss' : ''}`}>{m === null ? '—' : formatPercent(m)}</td>
                      <td className="num">{product.gst_rate}%</td>
                      <td className="num">
                        {product.track_stock ? formatQuantity(product.stock, product.unit) : <span className="muted">Not tracked</span>}
                        {product.low_stock && <span className="badge is-warning">Low</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-empty">{search || categoryId ? 'No products match.' : 'No products yet. Add one, or import a CSV from your old system.'}</p>}
      </section>

      <ProductDialog product={editing} categories={categories.data || []} onClose={() => setEditing(null)}
        onSaved={() => { setEditing(null); products.reload(); categories.reload(); }} />
      <CategoriesDialog open={managingCategories} categories={categories.data || []} onClose={() => setManagingCategories(false)}
        onChanged={() => { categories.reload(); products.reload(); }} />
    </>
  );
}

function ProductDialog({ product, categories, onClose, onSaved }) {
  const isNew = product === 'new';
  return (
    <Dialog open={Boolean(product)} title={isNew ? 'Add product' : 'Edit product'} onClose={onClose} wide>
      {product && <ProductForm key={isNew ? 'new' : product.id} product={isNew ? null : product} categories={categories} onCancel={onClose} onSaved={onSaved} />}
    </Dialog>
  );
}

function ProductForm({ product, categories, onCancel, onSaved }) {
  const [form, setForm] = useState(product ? toForm(product) : emptyForm);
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
    const data = {
      name: form.name, barcode: form.barcode.trim() || null, category_id: form.category_id ? Number(form.category_id) : null,
      unit: form.unit, mrp: toPaise(form.mrp), price, cost, gst_rate: Number(form.gst_rate), track_stock: form.track_stock,
      reorder_level: form.reorder_level === '' ? null : Number(form.reorder_level), active: form.active,
    };
    if (!product) data.opening_stock = Number(form.opening_stock) || 0;
    setBusy(true);
    try {
      if (product) await api.updateProduct(product.id, data);
      else await api.createProduct(data);
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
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

function CategoriesDialog({ open, categories, onClose, onChanged }) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');

  async function run(action) {
    setError('');
    try {
      await action();
      onChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <Dialog open={open} title="Categories" onClose={onClose}>
      <form className="inline-form" onSubmit={(event) => { event.preventDefault(); run(async () => { await api.addCategory(name); setName(''); }); }}>
        <label className="field grow"><span>New category</span><input value={name} maxLength={60} onChange={(event) => setName(event.target.value)} placeholder="e.g. Dairy" /></label>
        <button type="submit" className="primary-button" disabled={!name.trim()}>Add</button>
      </form>
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <ul className="category-list">
        {categories.map((category) => (
          <li key={category.id}>
            <span><strong>{category.name}</strong><small>{category.product_count} products</small></span>
            <span>
              <button type="button" className="text-button" onClick={() => { const next = window.prompt('Rename category', category.name); if (next && next.trim()) run(() => api.renameCategory(category.id, next)); }}>Rename</button>
              <button type="button" className="text-button danger-text" onClick={() => { if (window.confirm(`Delete ${category.name}? Its products become uncategorised.`)) run(() => api.deleteCategory(category.id)); }}>Delete</button>
            </span>
          </li>
        ))}
        {!categories.length && <li className="admin-empty">No categories yet.</li>}
      </ul>
    </Dialog>
  );
}
