import { useCallback, useEffect, useRef, useState } from 'react';
import AudioRecorder from '../components/AudioRecorder';
import BillDialog from '../components/BillDialog';
import Icon from '../components/Icon';
import PaymentDialog from '../components/PaymentDialog';
import { useApp } from '../lib/appContext';
import { formatMoney, formatQuantity, toPaise } from '../lib/format';
import { api } from '../services/api';

const HELD_KEY = 'quicknote-held-bills';
const AUTOPRINT_KEY = 'quicknote-autoprint';
const WHOLE = new Set(['pcs', 'pack']);
const EMPTY_DISCOUNT = { type: 'amount', text: '' };
const EMPTY_CUSTOMER = { phone: '', name: '' };

const readHeld = () => {
  try { return JSON.parse(localStorage.getItem(HELD_KEY)) || []; } catch { return []; }
};

function discountValue(discount) {
  if (discount.type === 'percent') return Number(discount.text) || 0;
  return toPaise(discount.text) || 0;
}

/** "3*amul" → { quantity: 3, text: "amul" } */
function parseEntry(raw) {
  const match = raw.trim().match(/^(\d+(?:\.\d+)?)\s*[*x×]\s*(.+)$/i);
  return match ? { quantity: Number(match[1]), text: match[2].trim() } : { quantity: 1, text: raw.trim() };
}

export default function Pos() {
  const { settings } = useApp();
  const [cart, setCart] = useState([]);
  const [discount, setDiscount] = useState(EMPTY_DISCOUNT);
  const [customer, setCustomer] = useState(EMPTY_CUSTOMER);
  const [quote, setQuote] = useState({ data: null, error: '' });
  const [entry, setEntry] = useState('');
  const [results, setResults] = useState([]);
  const [highlight, setHighlight] = useState(0);
  const [notice, setNotice] = useState(null);
  const [frequent, setFrequent] = useState([]);
  const [held, setHeld] = useState(readHeld);
  const [showHeld, setShowHeld] = useState(false);
  const [paying, setPaying] = useState(false);
  const [saleError, setSaleError] = useState('');
  const [completed, setCompleted] = useState(null);
  const [focusLine, setFocusLine] = useState(null);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [autoPrint, setAutoPrint] = useState(() => localStorage.getItem(AUTOPRINT_KEY) === '1');
  const searchRef = useRef(null);
  const quoteRequest = useRef(0);

  const focusSearch = useCallback(() => setTimeout(() => {
    window.getSelection()?.removeAllRanges(); // a stale caret elsewhere would swallow scanner input
    searchRef.current?.focus();
  }, 0), []);

  const loadFrequent = useCallback(() => {
    api.frequentProducts().then((data) => setFrequent(data.items)).catch(() => {});
  }, []);
  useEffect(loadFrequent, [loadFrequent]);

  // Search as you type (scanners type fast and press Enter, which is handled separately).
  useEffect(() => {
    const { text } = parseEntry(entry);
    if (text.length < 2 || /^\d{6,}$/.test(text)) {
      setResults([]);
      return undefined;
    }
    let active = true;
    const timer = setTimeout(() => {
      api.products({ q: text, limit: 12 }).then((data) => {
        if (active) { setResults(data.items); setHighlight(0); }
      }).catch(() => {});
    }, 150);
    return () => { active = false; clearTimeout(timer); };
  }, [entry]);

  // The server prices the cart (GST, discount split, round-off) so the screen matches the bill exactly.
  useEffect(() => {
    if (!cart.length) {
      setQuote({ data: null, error: '' });
      return undefined;
    }
    const id = ++quoteRequest.current;
    const timer = setTimeout(() => {
      api.quote({
        items: cart.map((line) => ({ product_id: line.product.id, quantity: line.quantity })),
        discount_type: discount.type,
        discount_value: discountValue(discount),
      })
        .then((data) => { if (id === quoteRequest.current) setQuote({ data, error: '' }); })
        .catch((error) => { if (id === quoteRequest.current) setQuote((previous) => ({ data: previous.data, error: error.message })); });
    }, 120);
    return () => clearTimeout(timer);
  }, [cart, discount]);

  // Look up a returning customer's name from their phone number.
  useEffect(() => {
    if (!/^\d{10}$/.test(customer.phone) || customer.name) return undefined;
    let active = true;
    api.customers(customer.phone).then((found) => {
      const match = found.find((entryItem) => entryItem.phone === customer.phone);
      if (active && match?.name) setCustomer((current) => (current.name ? current : { ...current, name: match.name }));
    }).catch(() => {});
    return () => { active = false; };
  }, [customer.phone, customer.name]);

  const addProduct = useCallback((product, quantity = 1) => {
    setSaleError('');
    setCart((previous) => {
      const index = previous.findIndex((line) => line.product.id === product.id);
      if (index === -1) return [...previous, { product, quantity }];
      const next = [...previous];
      next[index] = { ...next[index], quantity: Math.round((next[index].quantity + quantity) * 1000) / 1000 };
      return next;
    });
    if (!WHOLE.has(product.unit)) setFocusLine(product.id);
    setNotice(product.track_stock && product.stock - quantity < 0
      ? { tone: 'warning', text: `${product.name}: stock shows ${formatQuantity(product.stock, product.unit)}. Recount it later.` }
      : null);
  }, []);

  async function submitEntry(event) {
    event.preventDefault();
    const { quantity, text } = parseEntry(entry);
    if (!text) return;
    if (/^\d{6,}$/.test(text)) {
      // Clear straight away: the next scan may start before this lookup returns.
      setEntry('');
      setResults([]);
      try {
        addProduct(await api.productByBarcode(text), quantity);
      } catch (error) {
        setNotice({ tone: 'error', text: error.status === 404 ? `No product with barcode ${text}. Add it under Products.` : error.message });
      }
      return;
    }
    const product = results[highlight];
    if (product) {
      addProduct(product, quantity);
      setEntry('');
      setResults([]);
    } else {
      setNotice({ tone: 'error', text: `Nothing matches “${text}”.` });
    }
  }

  function onSearchKey(event) {
    if (event.key === 'ArrowDown' && results.length) { event.preventDefault(); setHighlight((h) => (h + 1) % results.length); }
    if (event.key === 'ArrowUp' && results.length) { event.preventDefault(); setHighlight((h) => (h - 1 + results.length) % results.length); }
    if (event.key === 'Escape') { setEntry(''); setResults([]); }
  }

  function setQuantity(productId, quantity) {
    setCart((previous) => previous.map((line) => (line.product.id === productId ? { ...line, quantity } : line)));
  }

  function removeLine(productId) {
    setCart((previous) => previous.filter((line) => line.product.id !== productId));
    focusSearch();
  }

  function clearBill() {
    setCart([]);
    setDiscount(EMPTY_DISCOUNT);
    setCustomer(EMPTY_CUSTOMER);
    setSaleError('');
    setNotice(null);
    focusSearch();
  }

  function holdBill() {
    if (!cart.length) return;
    const next = [{ id: Date.now(), at: new Date().toISOString(), cart, discount, customer, total: quote.data?.total ?? null }, ...held];
    setHeld(next);
    localStorage.setItem(HELD_KEY, JSON.stringify(next));
    clearBill();
    setNotice({ tone: 'info', text: 'Bill held. Resume it from “Held bills”.' });
  }

  function resumeBill(heldBill) {
    if (cart.length && !window.confirm('Replace the current bill with the held one? The current items will be cleared.')) return;
    const next = held.filter((entryItem) => entryItem.id !== heldBill.id);
    setHeld(next);
    localStorage.setItem(HELD_KEY, JSON.stringify(next));
    setCart(heldBill.cart);
    setDiscount(heldBill.discount);
    setCustomer(heldBill.customer);
    setShowHeld(false);
    focusSearch();
  }

  async function handleVoiceItems(items) {
    const matched = items.filter((item) => item.matched);
    const missing = items.filter((item) => !item.matched).map((item) => item.heard);
    if (matched.length) {
      const { items: products } = await api.products({ ids: matched.map((item) => item.product_id).join(',') });
      const byId = Object.fromEntries(products.map((product) => [product.id, product]));
      for (const item of matched) {
        const product = byId[item.product_id];
        if (product) addProduct(product, WHOLE.has(product.unit) ? Math.max(1, Math.round(item.quantity)) : item.quantity);
      }
    }
    if (!matched.length) return { error: true, message: `Couldn't find ${missing.join(', ')} in your products. Search for them instead.` };
    return {
      error: false,
      message: `Added ${matched.length} ${matched.length === 1 ? 'item' : 'items'}.${missing.length ? ` Not found: ${missing.join(', ')}.` : ''}`,
    };
  }

  async function completeSale({ payments, cashTendered }) {
    setSaleError('');
    try {
      const bill = await api.createBill({
        items: cart.map((line) => ({ product_id: line.product.id, quantity: line.quantity })),
        discount_type: discount.type,
        discount_value: discountValue(discount),
        payments,
        cash_tendered: cashTendered,
        customer_phone: customer.phone || undefined,
        customer_name: customer.name || undefined,
      });
      setPaying(false);
      clearBill();
      setCompleted(bill);
      loadFrequent();
      if (autoPrint) setTimeout(() => window.print(), 50);
    } catch (error) {
      setSaleError(error.message);
      if (error.status === 409) setDiscount((current) => ({ ...current })); // re-price
      throw error;
    }
  }

  // Keyboard shortcuts: F2 search, F4 pay, F8 hold. Typing anywhere that isn't a text field goes to
  // the search box, so a barcode scanner never loses characters (e.g. just after a dialog closes).
  useEffect(() => {
    function onKey(event) {
      if (paying || completed) return;
      const target = event.target;
      const inField = target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));
      if (!inField && !event.ctrlKey && !event.metaKey && !event.altKey && event.key.length === 1) {
        window.getSelection()?.removeAllRanges();
        searchRef.current?.focus();
        return;
      }
      if (event.key === 'F2') { event.preventDefault(); searchRef.current?.focus(); }
      if (event.key === 'F4' && cart.length && quote.data && !quote.error) { event.preventDefault(); setPaying(true); }
      if (event.key === 'F8') { event.preventDefault(); holdBill(); }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const q = quote.data;
  const quoteLines = Object.fromEntries((q?.items || []).map((line) => [line.product_id, line]));
  const itemCount = cart.reduce((sum, line) => sum + (WHOLE.has(line.product.unit) ? line.quantity : 1), 0);
  const canPay = cart.length > 0 && q && !quote.error && q.items.length === cart.length;

  return (
    <div className="pos-grid">
      <section className="pos-main" aria-label="Current bill">
        <form className="pos-search" onSubmit={submitEntry} role="search">
          <label className="search-box pos-search-box">
            <Icon name="search" size={20} />
            <span className="visually-hidden">Scan a barcode or search products</span>
            <input ref={searchRef} autoFocus value={entry} onChange={(event) => setEntry(event.target.value)} onKeyDown={onSearchKey}
              placeholder="Scan barcode or type a product (3*atta adds 3)" autoComplete="off"
              role="combobox" aria-expanded={results.length > 0} aria-controls="pos-results" aria-activedescendant={results.length ? `pos-result-${highlight}` : undefined} />
            <kbd>F2</kbd>
          </label>
          {results.length > 0 && (
            <ul className="pos-results" id="pos-results" role="listbox">
              {results.map((product, index) => (
                <li key={product.id} id={`pos-result-${index}`} role="option" aria-selected={index === highlight}
                  onMouseDown={(event) => { event.preventDefault(); addProduct(product, parseEntry(entry).quantity); setEntry(''); setResults([]); }}
                  onMouseEnter={() => setHighlight(index)}>
                  <span>
                    <strong>{product.name}</strong>
                    <small>{[product.barcode, product.category_name, product.track_stock ? `${formatQuantity(product.stock, product.unit)} in stock` : null].filter(Boolean).join(' · ')}</small>
                  </span>
                  <span className="num">{formatMoney(product.price)}<small>/{product.unit}</small></span>
                </li>
              ))}
            </ul>
          )}
        </form>
        {notice && <p className={`pos-notice is-${notice.tone}`} role="status">{notice.text}</p>}

        <div className="admin-card cart-card">
          {cart.length ? (
            <div className="table-scroll">
              <table className="data-table cart-table">
                <thead>
                  <tr><th scope="col">Item</th><th scope="col" className="num">Rate</th><th scope="col">Qty</th><th scope="col" className="num">Amount</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr>
                </thead>
                <tbody>
                  {cart.map((line, index) => (
                    <CartLine key={line.product.id} index={index + 1} line={line} priced={quoteLines[line.product.id]}
                      autoFocus={focusLine === line.product.id} onQuantity={setQuantity} onRemove={removeLine} onDone={focusSearch} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="cart-empty">
              <span className="empty-icon"><Icon name="bag" size={22} /></span>
              <h2>New bill</h2>
              <p>Scan a barcode, type a product name, tap a best seller or use voice entry.</p>
            </div>
          )}
        </div>

        <section className="admin-card quick-card" aria-labelledby="quick-title">
          <h2 id="quick-title">Best sellers</h2>
          {frequent.length ? (
            <div className="quick-grid">
              {frequent.map((product) => (
                <button key={product.id} type="button" className="quick-item" onClick={() => { addProduct(product); focusSearch(); }}>
                  <span>{product.name}</span><strong>{formatMoney(product.price)}</strong>
                </button>
              ))}
            </div>
          ) : <p className="admin-empty">Your most-sold products will appear here for one-tap billing.</p>}
        </section>
        <AudioRecorder onItems={handleVoiceItems} onProcessingChange={setIsTranscribing} disabled={paying} />
      </section>

      <aside className="pos-side" aria-label="Payment">
        <div className="admin-card totals-card">
          <div className="totals-head">
            <h2>Bill total</h2>
            <span>{cart.length} {cart.length === 1 ? 'line' : 'lines'} · {formatQuantity(itemCount, 'pcs')} items</span>
          </div>
          <p className="grand-total" aria-live="polite">{formatMoney(q?.total ?? 0)}</p>
          <dl className="totals-list">
            <dt>Subtotal</dt><dd>{formatMoney(q?.subtotal ?? 0)}</dd>
            <dt>
              <span>Discount</span>
              <span className="discount-input">
                <span className="segmented mini" role="group" aria-label="Discount type">
                  <button type="button" aria-pressed={discount.type === 'amount'} onClick={() => setDiscount({ ...discount, type: 'amount' })}>₹</button>
                  <button type="button" aria-pressed={discount.type === 'percent'} onClick={() => setDiscount({ ...discount, type: 'percent' })}>%</button>
                </span>
                <input inputMode="decimal" value={discount.text} placeholder="0" aria-label={`Discount in ${discount.type === 'percent' ? 'percent' : 'rupees'}`}
                  onChange={(event) => setDiscount({ ...discount, text: event.target.value.replace(/[^\d.]/g, '') })} />
              </span>
            </dt>
            <dd>−{formatMoney(q?.discount ?? 0)}</dd>
            {q?.round_off ? <><dt>Round off</dt><dd>{q.round_off > 0 ? '+' : '−'}{formatMoney(Math.abs(q.round_off))}</dd></> : null}
            <dt className="muted">GST included</dt><dd className="muted">{formatMoney(q?.tax_total ?? 0)}</dd>
            {q?.savings_vs_mrp > 0 && <><dt className="savings">Customer saves</dt><dd className="savings">{formatMoney(q.savings_vs_mrp)}</dd></>}
          </dl>
          {quote.error && <p className="form-message is-error" role="alert">{quote.error}</p>}
          {settings.cashier_max_discount_percent !== undefined && discount.text && <p className="hint">Cashiers can give up to {settings.cashier_max_discount_percent}%.</p>}

          <div className="customer-fields">
            <label className="field">
              <span>Customer phone (optional)</span>
              <input inputMode="tel" value={customer.phone} maxLength={15}
                onChange={(event) => setCustomer({ phone: event.target.value.replace(/[^\d+]/g, ''), name: '' })} />
            </label>
            {customer.phone && (
              <label className="field"><span>Name</span><input value={customer.name} maxLength={80} onChange={(event) => setCustomer({ ...customer, name: event.target.value })} /></label>
            )}
          </div>

          <button type="button" className="primary-button pay-button" disabled={!canPay || isTranscribing} onClick={() => setPaying(true)}>
            Take payment <kbd>F4</kbd>
          </button>
          <div className="pos-secondary-actions">
            <button type="button" className="secondary-button" disabled={!cart.length} onClick={holdBill}>Hold <kbd>F8</kbd></button>
            <button type="button" className="secondary-button" disabled={!held.length} onClick={() => setShowHeld(!showHeld)} aria-expanded={showHeld}>
              Held bills{held.length ? ` (${held.length})` : ''}
            </button>
            <button type="button" className="secondary-button danger-text" disabled={!cart.length} onClick={() => { if (window.confirm('Clear this bill?')) clearBill(); }}>Clear</button>
          </div>
          {showHeld && held.length > 0 && (
            <ul className="held-list">
              {held.map((heldBill) => (
                <li key={heldBill.id}>
                  <span>
                    <strong>{heldBill.cart.length} items{heldBill.total !== null ? ` · ${formatMoney(heldBill.total)}` : ''}</strong>
                    <small>{new Date(heldBill.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}{heldBill.customer.phone ? ` · ${heldBill.customer.phone}` : ''}</small>
                  </span>
                  <button type="button" className="text-button" onClick={() => resumeBill(heldBill)}>Resume</button>
                </li>
              ))}
            </ul>
          )}
          <label className="switch autoprint">
            <input type="checkbox" checked={autoPrint} onChange={(event) => { setAutoPrint(event.target.checked); localStorage.setItem(AUTOPRINT_KEY, event.target.checked ? '1' : '0'); }} />
            <span>Print receipt automatically</span>
          </label>
        </div>
      </aside>

      <PaymentDialog open={paying} total={q?.total ?? 0} error={saleError} onClose={() => { setPaying(false); setSaleError(''); focusSearch(); }} onConfirm={completeSale} />
      <BillDialog bill={completed} onClose={() => { setCompleted(null); focusSearch(); }}
        primaryAction={<button type="button" className="primary-button" data-autofocus onClick={() => { setCompleted(null); focusSearch(); }}>New bill <kbd>Enter</kbd></button>} />
    </div>
  );
}

function CartLine({ index, line, priced, autoFocus, onQuantity, onRemove, onDone }) {
  const { product, quantity } = line;
  const whole = WHOLE.has(product.unit);
  const [text, setText] = useState(String(quantity));
  const [lastQuantity, setLastQuantity] = useState(quantity);
  if (quantity !== lastQuantity) {
    setLastQuantity(quantity);
    setText(String(quantity));
  }

  function commit(value) {
    const number = Number(value);
    if (!value || !(number > 0)) return;
    onQuantity(product.id, whole ? Math.max(1, Math.round(number)) : Math.round(number * 1000) / 1000);
  }

  const amount = priced ? priced.line_total : Math.round(product.price * quantity);
  return (
    <tr>
      <td className="cart-item">
        <span className="item-name"><span className="line-no">{index}.</span> {product.name}</span>
        <small className="line-meta">{product.mrp && product.mrp > product.price ? `MRP ${formatMoney(product.mrp)} · ` : ''}GST {product.gst_rate}%</small>
      </td>
      <td className="num cart-rate">{formatMoney(product.price)}<small className="line-meta">/{product.unit}</small></td>
      <td className="cart-qty">
        <div className="qty-control">
          {whole && <button type="button" className="icon-button" aria-label={`One less ${product.name}`} disabled={quantity <= 1} onClick={() => onQuantity(product.id, quantity - 1)}><Icon name="minus" size={16} /></button>}
          <input inputMode="decimal" aria-label={`Quantity of ${product.name}`} value={text} autoFocus={autoFocus}
            onFocus={(event) => event.target.select()}
            onChange={(event) => { setText(event.target.value); commit(event.target.value); }}
            onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); onDone(); } }} />
          {!whole && <span className="unit-label">{product.unit}</span>}
          {whole && <button type="button" className="icon-button" aria-label={`One more ${product.name}`} onClick={() => onQuantity(product.id, quantity + 1)}><Icon name="plus" size={16} /></button>}
        </div>
      </td>
      <td className="num line-amount">{formatMoney(amount)}</td>
      <td className="cart-remove"><button type="button" className="icon-button delete-dish" aria-label={`Remove ${product.name}`} onClick={() => onRemove(product.id)}><Icon name="trash" size={17} /></button></td>
    </tr>
  );
}
