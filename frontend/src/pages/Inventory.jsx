import { useEffect, useState } from 'react';
import Icon from '../components/Icon';
import Dialog from '../components/ui/Dialog';
import { formatDateTime, formatQuantity } from '../lib/format';
import { useApi } from '../lib/useApi';
import { api } from '../services/api';

const REASONS = {
  received: { label: 'Goods received', help: 'How many came in', verb: 'Add' },
  damaged: { label: 'Damaged / expired', help: 'How many to write off', verb: 'Write off' },
  correction: { label: 'Stock count', help: 'How many you counted on the shelf', verb: 'Set stock' },
};
const PAGE = 50;
const MOVEMENT_LABELS = { opening: 'Opening stock', sale: 'Sale', void: 'Bill cancelled', received: 'Received', damaged: 'Damaged / expired', correction: 'Count correction' };

export default function Inventory() {
  const [adjusting, setAdjusting] = useState(null); // null | {} | product
  const [filterProduct, setFilterProduct] = useState(null);
  const low = useApi(() => api.products({ low_stock: true, limit: 1000 }), []);
  const [shown, setShown] = useState(PAGE);
  const movements = useApi(() => api.movements({ product_id: filterProduct?.id, limit: shown }), [filterProduct?.id, shown]);

  function showProduct(product) {
    setShown(PAGE);
    setFilterProduct(product);
  }

  function saved() {
    setAdjusting(null);
    low.reload();
    movements.reload();
  }

  return (
    <>
      <div className="admin-title-row">
        <div className="page-heading">
          <h1>Stock</h1>
          <p>Record deliveries, damage and shelf counts. Sales and cancelled bills update stock automatically.</p>
        </div>
        <div className="admin-actions">
          <button type="button" className="primary-button" onClick={() => setAdjusting({})}><Icon name="plus" size={16} /> Adjust stock</button>
        </div>
      </div>
      <div className="admin-stack">
        <section className="admin-card">
          <div className="admin-card-heading">
            <div><h2>Low stock</h2><p>At or below the reorder level, or out of stock. Reorder these.</p></div>
          </div>
          {low.data?.items.length ? (
            <div className="table-scroll">
              <table className="data-table stack-table">
                <thead><tr><th scope="col">Product</th><th scope="col">Category</th><th scope="col" className="num">In stock</th><th scope="col" className="num">Reorder at</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
                <tbody>
                  {low.data.items.map((product) => (
                    <tr key={product.id}>
                      <td data-label="Product"><span className="item-name">{product.name}</span>{product.barcode && <small className="line-meta">{product.barcode}</small>}</td>
                      <td data-label="Category">{product.category_name || '—'}</td>
                      <td data-label="In stock" className={`num ${product.stock <= 0 ? 'is-loss' : ''}`}>{formatQuantity(product.stock, product.unit)}</td>
                      <td data-label="Reorder at" className="num">{product.reorder_level === null ? '—' : formatQuantity(product.reorder_level, product.unit)}</td>
                      <td className="row-actions">
                        <button type="button" className="text-button" onClick={() => setAdjusting(product)}>Receive</button>
                        <button type="button" className="text-button" onClick={() => showProduct(product)}>History</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="admin-empty">{low.loading ? 'Loading…' : 'Nothing is running low.'}</p>}
        </section>

        <section className="admin-card">
          <div className="admin-card-heading">
            <div>
              <h2>{filterProduct ? `Stock history: ${filterProduct.name}` : 'Recent stock changes'}</h2>
              <p>Every change to stock, with who made it and why.</p>
            </div>
            {filterProduct && <button type="button" className="secondary-button" onClick={() => showProduct(null)}>Show all products</button>}
          </div>
          {movements.data?.length ? (
            <div className="table-scroll">
              <table className="data-table stack-table">
                <thead><tr><th scope="col">When</th><th scope="col">Product</th><th scope="col">Reason</th><th scope="col" className="num">Change</th><th scope="col" className="num">Stock after</th><th scope="col">By</th><th scope="col">Note</th></tr></thead>
                <tbody>
                  {movements.data.map((move) => (
                    <tr key={move.id}>
                      <td data-label="When" className="nowrap">{formatDateTime(move.created_at)}</td>
                      <td data-label="Product"><button type="button" className="link-button product-link" onClick={() => showProduct({ id: move.product_id, name: move.product_name })}>{move.product_name}</button></td>
                      <td data-label="Reason">{MOVEMENT_LABELS[move.reason] || move.reason}{move.bill_number ? ` · bill #${move.bill_number}` : ''}</td>
                      <td data-label="Change" className={`num ${move.change < 0 ? 'is-loss' : 'is-gain'}`}>{move.change > 0 ? '+' : '−'}{formatQuantity(Math.abs(move.change), move.unit)}</td>
                      <td data-label="Stock after" className="num">{formatQuantity(move.stock_after, move.unit)}</td>
                      <td data-label="By">{move.user_name}</td>
                      <td data-label="Note">{move.note || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {movements.data.length >= shown && shown < 1000 && (
                <div className="table-more">
                  <button type="button" className="secondary-button" disabled={movements.loading} onClick={() => setShown((n) => Math.min(n + 100, 1000))}>
                    {movements.loading ? 'Loading…' : 'Show older changes'}
                  </button>
                </div>
              )}
            </div>
          ) : <p className="admin-empty">{movements.loading ? 'Loading…' : 'No stock changes yet.'}</p>}
        </section>
      </div>
      <Dialog open={Boolean(adjusting)} title="Adjust stock" onClose={() => setAdjusting(null)}>
        {adjusting && <AdjustForm initialProduct={adjusting.id ? adjusting : null} onCancel={() => setAdjusting(null)} onSaved={saved} />}
      </Dialog>
    </>
  );
}

function AdjustForm({ initialProduct, onCancel, onSaved }) {
  const [product, setProduct] = useState(initialProduct);
  const [search, setSearch] = useState('');
  const [matches, setMatches] = useState([]);
  const [searched, setSearched] = useState('');
  const [reason, setReason] = useState('received');
  const [quantity, setQuantity] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (product || search.trim().length < 2) { setMatches([]); setSearched(''); return undefined; }
    let active = true;
    const timer = setTimeout(() => {
      const term = search.trim();
      api.products({ q: term, limit: 8 }).then((data) => { if (active) { setMatches(data.items); setSearched(term); } }).catch(() => {});
    }, 150);
    return () => { active = false; clearTimeout(timer); };
  }, [search, product]);

  const untracked = product && !product.track_stock;
  const current = untracked ? 0 : product?.stock ?? 0; // untracked stock was never kept, so counting starts at 0
  const amount = Number(quantity);
  const after = product && quantity !== '' && amount >= 0
    ? reason === 'received' ? current + amount : reason === 'damaged' ? current - amount : amount
    : null;

  function pick(match) {
    setProduct(match);
    setSearch('');
    if (!match.track_stock && reason === 'damaged') setReason('correction');
  }

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      await api.adjustStock({ product_id: product.id, reason, quantity: amount, note, start_tracking: untracked });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      {product ? (
        <div className="picked-product">
          <span><strong>{product.name}</strong><small>{untracked ? 'Stock not tracked yet' : `In stock: ${formatQuantity(product.stock, product.unit)}`}</small></span>
          {!initialProduct && <button type="button" className="text-button" onClick={() => setProduct(null)}>Change</button>}
        </div>
      ) : (
        <div className="field">
          <span>Product</span>
          <input autoFocus value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by name or scan barcode"
            onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); if (matches[0]) pick(matches[0]); } }} />
          {matches.length > 0 && (
            <ul className="pick-list">
              {matches.map((match) => (
                <li key={match.id}><button type="button" onClick={() => pick(match)}>{match.name}<small>{match.track_stock ? `${formatQuantity(match.stock, match.unit)} in stock` : 'Not tracked yet'}</small></button></li>
              ))}
            </ul>
          )}
          {search.trim().length >= 2 && searched === search.trim() && !matches.length && <small className="field-hint is-error">No product matches “{search.trim()}”.</small>}
          {matches.length > 0 && <small className="field-hint">Tap a product in the list (or press Enter for the first one).</small>}
        </div>
      )}
      <div className="segmented" role="group" aria-label="Reason">
        {Object.entries(REASONS).map(([id, option]) => (
          <button key={id} type="button" aria-pressed={reason === id} disabled={untracked && id === 'damaged'} onClick={() => setReason(id)}>{option.label}</button>
        ))}
      </div>
      <label className="field">
        <span>{REASONS[reason].help}{product ? ` (${product.unit})` : ''}</span>
        <input required inputMode="decimal" value={quantity} onChange={(event) => setQuantity(event.target.value.replace(/[^\d.]/g, ''))} />
      </label>
      <label className="field"><span>Note (optional)</span><input value={note} maxLength={300} onChange={(event) => setNote(event.target.value)} placeholder={reason === 'received' ? 'Supplier invoice no.' : ''} /></label>
      {untracked && (
        <p className="pos-notice is-info">Stock isn't tracked for {product.name} yet. Saving turns tracking on, so sales will reduce it from now on.</p>
      )}
      {after !== null && <p className="hint">Stock will be <strong>{formatQuantity(after, product.unit)}</strong>.</p>}
      {error && <p className="form-message is-error" role="alert">{error}</p>}
      <div className="dialog-footer is-inline">
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        {!product && <span className="field-hint">Choose a product first.</span>}
        <button type="submit" className="primary-button" disabled={!product || quantity === '' || busy}>{busy ? 'Saving…' : REASONS[reason].verb}</button>
      </div>
    </form>
  );
}
