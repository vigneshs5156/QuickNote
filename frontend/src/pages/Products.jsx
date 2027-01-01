import { useRef, useState } from 'react';
import Icon from '../components/Icon';
import ProductDialog, { ProductThumb } from '../components/ProductDialog';
import Dialog from '../components/ui/Dialog';
import { downloadText, formatMoney, formatPercent, formatQuantity, margin } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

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
            <table className="data-table stack-table">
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
                      <td data-label="Product" className="product-cell">
                        <ProductThumb product={product} size={40} />
                        <span>
                        <button type="button" className="link-button product-link" onClick={() => setEditing(product)}>{product.name}</button>
                        {!product.active && <span className="badge">Hidden</span>}
                        {product.barcode && <small className="line-meta">{product.barcode}</small>}
                        </span>
                      </td>
                      <td data-label="Category">{product.category_name || '—'}</td>
                      <td data-label="MRP" className="num">{product.mrp ? formatMoney(product.mrp) : '—'}</td>
                      <td data-label="Price" className="num">{formatMoney(product.price)}<small className="line-meta">/{product.unit}</small></td>
                      <td data-label="Cost" className="num">{product.cost === null ? <span className="cost-flag">Not set</span> : formatMoney(product.cost)}</td>
                      <td data-label="Margin" className={`num ${m !== null && m < 0 ? 'is-loss' : ''}`}>{m === null ? '—' : formatPercent(m)}</td>
                      <td data-label="GST" className="num">{product.gst_rate}%</td>
                      <td data-label="Stock" className="num">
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
