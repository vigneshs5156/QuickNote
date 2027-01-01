import { useCallback, useEffect, useRef, useState } from 'react';
import AudioRecorder from '../components/AudioRecorder';
import BillDialog from '../components/BillDialog';
import Icon from '../components/Icon';
import PaymentDialog from '../components/PaymentDialog';
import ShiftPanel from '../components/ShiftPanel';
import { CollectDialog } from '../components/Khata';
import ProductDialog, { ProductThumb } from '../components/ProductDialog';
import { hasRole, useApp } from '../lib/appContext';
import { formatMoney, formatQuantity, toPaise } from '../lib/format';
import { api } from '../services/api';

const HELD_KEY = 'quicknote-held-bills';
const AUTOPRINT_KEY = 'quicknote-autoprint';
const WHOLE = new Set(['pcs', 'pack']);
const EMPTY_DISCOUNT = { type: 'amount', text: '' };
const EMPTY_CUSTOMER = { phone: '', name: '' };

const usesTouchInput = () => window.matchMedia('(pointer: coarse)').matches;

/** The bill being made, kept while the cashier looks at another page (in memory only: a reload starts afresh). */
let draft = null;

const readHeld = () => {
  try { return JSON.parse(localStorage.getItem(HELD_KEY)) || []; } catch { return []; }
};

const PHONE = /^\+?\d{6,15}$/;
const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/** This device's changes since it opened the order (cart − base), put on top of the latest saved items, so
 * two people adding to the same table at once both keep what they added. */
function mergeItems(latest, base, cart) {
  const quantities = new Map(latest.map((item) => [item.product_id, item.quantity]));
  const mine = new Map(cart.map((line) => [line.product.id, line.quantity]));
  for (const id of new Set([...Object.keys(base).map(Number), ...mine.keys()])) {
    const next = Math.round(((quantities.get(id) || 0) + (mine.get(id) || 0) - (base[id] || 0)) * 1000) / 1000;
    if (next > 0) quantities.set(id, next); else quantities.delete(id);
  }
  return [...quantities].map(([product_id, quantity]) => ({ product_id, quantity }));
}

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
  const { settings, user } = useApp();
  const pendingKey = `quicknote-pending-sale:${settings.code}:${user.id}`;
  const [pendingSale, setPendingSale] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(pendingKey)); } catch { return null; }
  });
  const submittingSale = useRef(false);
  const canEditProducts = hasRole(user, 'manager');
  const [newProduct, setNewProduct] = useState(null); // null | { name?, barcode? } pre-fill for the add dialog
  const [restored] = useState(() => (draft?.userId === user.id ? draft : null));
  const [cart, setCart] = useState(restored?.cart || []);
  const [discount, setDiscount] = useState(restored?.discount || EMPTY_DISCOUNT);
  const [customer, setCustomer] = useState(restored?.customer || EMPTY_CUSTOMER);
  const [view, setView] = useState('products'); // phones show one at a time: 'products' | 'bill'
  const [quote, setQuote] = useState({ data: null, error: '' });
  const [entry, setEntry] = useState('');
  const [results, setResults] = useState([]);
  const [highlight, setHighlight] = useState(0);
  const [notice, setNotice] = useState(null);
  const [frequent, setFrequent] = useState([]);
  const [catalog, setCatalog] = useState({ products: [], categories: [] });
  const [shelf, setShelf] = useState(null); // 'frequent' | 'all' | category id
  const [held, setHeld] = useState(readHeld);
  const [showHeld, setShowHeld] = useState(false);
  const [orders, setOrders] = useState([]); // unpaid orders on the server, from every device in the store
  const [showOrders, setShowOrders] = useState(false);
  const [openOrder, setOpenOrder] = useState(restored?.openOrder || null); // the unpaid order in the cart: { id, label, version, base, ... }
  const [naming, setNaming] = useState(null); // label being typed for a new order, or null
  const [savingOrder, setSavingOrder] = useState(false);
  const [paying, setPaying] = useState(false);
  const [saleError, setSaleError] = useState('');
  const [completed, setCompleted] = useState(null);
  const [shiftDialog, setShiftDialog] = useState(false);
  const [khata, setKhata] = useState(null); // { phone, customer } for a phone that owes on khata
  const [collecting, setCollecting] = useState(null);
  const [shiftRefresh, setShiftRefresh] = useState(0);
  const [focusLine, setFocusLine] = useState(null);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [autoPrint, setAutoPrint] = useState(() => localStorage.getItem(AUTOPRINT_KEY) === '1');
  const searchRef = useRef(null);
  const quoteRequest = useRef(0);

  useEffect(() => { draft = { userId: user.id, cart, discount, customer, openOrder }; }, [user.id, cart, discount, customer, openOrder]);

  const showView = useCallback((next) => {
    setView(next);
    if (window.matchMedia('(max-width: 719px)').matches) window.scrollTo(0, 0);
  }, []);

  const focusSearch = useCallback(() => setTimeout(() => {
    if (usesTouchInput()) {
      if (document.activeElement instanceof HTMLInputElement) document.activeElement.blur();
      return;
    }
    window.getSelection()?.removeAllRanges(); // a stale caret elsewhere would swallow scanner input
    searchRef.current?.focus();
  }, 0), []);

  // Shift dialogs: keep keystrokes in them while open, and send the scanner back to search when they close.
  const onShiftDialog = useCallback((open) => {
    setShiftDialog(open);
    if (!open) focusSearch();
  }, [focusSearch]);

  const loadFrequent = useCallback(() => {
    api.frequentProducts().then((data) => setFrequent(data.items)).catch(() => {});
  }, []);
  useEffect(loadFrequent, [loadFrequent]);

  // Unpaid orders change on other devices (a waiter's phone), so refresh them now and then.
  const loadOrders = useCallback(() => {
    api.openOrders().then(setOrders).catch(() => {});
  }, []);
  useEffect(() => {
    loadOrders();
    const timer = setInterval(loadOrders, 20000);
    window.addEventListener('focus', loadOrders);
    return () => { clearInterval(timer); window.removeEventListener('focus', loadOrders); };
  }, [loadOrders]);

  // Every product on sale, so the cashier can tap instead of typing.
  const loadCatalog = useCallback(() => {
    Promise.all([api.products({ limit: 2000 }), api.categories()])
      .then(([products, categories]) => setCatalog({ products: products.items, categories }))
      .catch(() => {});
  }, []);
  useEffect(loadCatalog, [loadCatalog]);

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

  // Show what a customer owes on khata, so the cashier can collect while they're at the counter.
  useEffect(() => {
    if (!/^\+?\d{6,15}$/.test(customer.phone)) return undefined;
    let active = true;
    api.customers(customer.phone).then((found) => {
      const match = found.find((entryItem) => entryItem.phone === customer.phone);
      if (active) setKhata({ phone: customer.phone, customer: match && match.balance > 0 ? match : null });
    }).catch(() => {});
    return () => { active = false; };
  }, [customer.phone, shiftRefresh]);
  const owing = khata?.phone === customer.phone ? khata.customer : null;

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
        setNotice(error.status === 404
          ? { tone: 'error', text: `No product with barcode ${text}.`, add: { barcode: text } }
          : { tone: 'error', text: error.message });
      }
      return;
    }
    const product = results[highlight];
    if (product) {
      addProduct(product, quantity);
      setEntry('');
      setResults([]);
    } else {
      setNotice({ tone: 'error', text: `Nothing matches “${text}”.`, add: { name: text } });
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
    setOpenOrder(null);
    setNaming(null);
    showView('products');
    focusSearch();
  }

  function orderBody(label) {
    const phone = PHONE.test(customer.phone) ? customer.phone : '';
    return {
      label,
      tz_offset: new Date().getTimezoneOffset(),
      items: cart.map((line) => ({ product_id: line.product.id, quantity: line.quantity })),
      discount_type: discount.type,
      discount_value: discountValue(discount),
      customer_phone: phone,
      customer_name: phone ? customer.name : '',
    };
  }

  /** Save the cart as a new unpaid order (numbered by the server, with an optional label) or back into the order it came from, then start afresh. */
  async function saveOrder(label) {
    setSavingOrder(true);
    try {
      let saved;
      let merged = false;
      if (openOrder) {
        try {
          saved = await api.updateOpenOrder(openOrder.id, { ...orderBody(openOrder.label), version: openOrder.version });
        } catch (error) {
          if (error.status !== 409) throw error;
          // Someone added to it on another device meanwhile: keep their items and add ours on top.
          const latest = await api.openOrder(openOrder.id);
          saved = await api.updateOpenOrder(openOrder.id, {
            ...orderBody(openOrder.label), items: mergeItems(latest.items, openOrder.base, cart), version: latest.version,
          });
          merged = true;
        }
      } else {
        saved = await api.createOpenOrder(orderBody(label ?? ''));
      }
      clearBill();
      setNotice({
        tone: 'info',
        text: merged
          ? `Saved ${saved.title}. Someone else added to it at the same time; both sets of items are kept.`
          : `Saved ${saved.title}. Open it from “Open orders” when they order more or are ready to pay.`,
      });
      loadOrders();
    } catch (error) {
      setNotice({ tone: 'error', text: error.message });
    } finally {
      setSavingOrder(false);
    }
  }

  /** Load an unpaid order into the cart, to add items or take payment. */
  async function openOrderInCart(order) {
    if (cart.length && openOrder?.id !== order.id
      && !window.confirm(`Open ${order.title}? The items in the current bill will be cleared.`)) return;
    try {
      const latest = await api.openOrder(order.id);
      const ids = latest.items.map((item) => item.product_id);
      const { items: products } = ids.length ? await api.products({ ids: ids.join(',') }) : { items: [] };
      const byId = Object.fromEntries(products.map((product) => [product.id, product]));
      const lines = latest.items.filter((item) => byId[item.product_id]).map((item) => ({ product: byId[item.product_id], quantity: item.quantity }));
      const missing = latest.items.filter((item) => !byId[item.product_id]).map((item) => item.name);
      setCart(lines);
      setDiscount(latest.discount_value
        ? { type: latest.discount_type, text: String(latest.discount_type === 'percent' ? latest.discount_value : latest.discount_value / 100) }
        : EMPTY_DISCOUNT);
      setCustomer({ phone: latest.customer_phone, name: latest.customer_name });
      setOpenOrder({
        id: latest.id, label: latest.label, title: latest.title, version: latest.version, createdAt: latest.created_at, createdBy: latest.created_by_name,
        base: Object.fromEntries(lines.map((line) => [line.product.id, line.quantity])),
      });
      setShowOrders(false);
      showView('bill');
      setNaming(null);
      setSaleError('');
      setNotice(missing.length ? { tone: 'warning', text: `Not for sale any more, left out: ${missing.join(', ')}.` } : null);
      focusSearch();
    } catch (error) {
      setNotice({ tone: 'error', text: error.message });
      loadOrders();
    }
  }

  async function cancelOrder(order) {
    if (!window.confirm(`Cancel the unpaid order “${order.title}”? Its items are dropped without a bill. This shows in the activity log.`)) return;
    try {
      await api.cancelOpenOrder(order.id);
      if (openOrder?.id === order.id) clearBill();
      setNotice({ tone: 'info', text: `Cancelled ${order.title}.` });
    } catch (error) {
      setNotice({ tone: 'error', text: error.message });
    }
    loadOrders();
  }

  function holdBill() {
    if (!cart.length || openOrder) return;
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

  async function completeSale({ payments, cashTendered, buyer }) {
    const payload = {
      items: cart.map((line) => ({ product_id: line.product.id, quantity: line.quantity })),
      discount_type: discount.type,
      discount_value: discountValue(discount),
      payments,
      cash_tendered: cashTendered,
      customer_phone: customer.phone || undefined,
      customer_name: customer.name || undefined,
      buyer_gstin: buyer?.gstin,
      buyer_name: buyer?.name,
      open_order_id: openOrder?.id,
      open_order_version: openOrder?.version,
    };
    if (pendingSale) {
      const { idempotency_key: key, ...original } = pendingSale;
      if (JSON.stringify(original) !== JSON.stringify(payload)) {
        setSaleError('A previous payment may have been saved. Close this dialog and retry that payment before making changes.');
        return;
      }
      return submitSale({ ...original, idempotency_key: key });
    }
    const key = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
    return submitSale({ ...payload, idempotency_key: key });
  }

  function rememberSale(payload) {
    setPendingSale(payload);
    try {
      if (payload) sessionStorage.setItem(pendingKey, JSON.stringify(payload));
      else sessionStorage.removeItem(pendingKey);
    } catch { /* The in-memory attempt still protects retries if storage is unavailable. */ }
  }

  async function submitSale(payload) {
    if (submittingSale.current) return;
    submittingSale.current = true;
    setSaleError('');
    rememberSale(payload);
    try {
      const bill = await api.createBill(payload);
      rememberSale(null);
      setPaying(false);
      clearBill();
      setCompleted(bill);
      setShiftRefresh((count) => count + 1);
      loadFrequent();
      loadCatalog(); // stock levels changed
      if (payload.open_order_id) loadOrders();
      if (autoPrint) setTimeout(() => window.print(), 50);
    } catch (error) {
      // A network or server error may arrive after the database committed the sale.
      // Keep the exact request for recovery, including after a page reload.
      if ([400, 404, 409, 422].includes(error.status)) rememberSale(null);
      setSaleError(error.message);
      setNotice({ tone: 'error', text: error.message });
      if (error.status === 409) setDiscount((current) => ({ ...current })); // re-price
      throw error;
    } finally {
      submittingSale.current = false;
    }
  }

  // Keyboard shortcuts: F2 search, F4 pay, F8 hold. Typing anywhere that isn't a text field goes to
  // the search box, so a barcode scanner never loses characters (e.g. just after a dialog closes).
  useEffect(() => {
    function onKey(event) {
      if (paying || completed || newProduct || shiftDialog || collecting) return;
      const target = event.target;
      const inField = target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));
      if (!inField && !event.ctrlKey && !event.metaKey && !event.altKey && event.key.length === 1) {
        window.getSelection()?.removeAllRanges();
        searchRef.current?.focus();
        return;
      }
      if (event.key === 'F2') { event.preventDefault(); searchRef.current?.focus(); }
      if (event.key === 'F4' && !pendingSale && cart.length && quote.data && !quote.error) { event.preventDefault(); setPaying(true); }
      if (event.key === 'F8') { event.preventDefault(); holdBill(); }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const q = quote.data;
  const quoteLines = Object.fromEntries((q?.items || []).map((line) => [line.product_id, line]));
  const itemCount = cart.reduce((sum, line) => sum + (WHOLE.has(line.product.unit) ? line.quantity : 1), 0);
  const shelves = [
    ...(frequent.length ? [{ key: 'frequent', label: 'Best sellers', count: frequent.length }] : []),
    { key: 'all', label: 'All', count: catalog.products.length },
    ...catalog.categories
      .map((category) => ({ key: category.id, label: category.name, count: catalog.products.filter((product) => product.category_id === category.id).length }))
      .filter((item) => item.count > 0),
  ];
  const activeShelf = shelves.some((item) => item.key === shelf) ? shelf : shelves[0].key;
  const shelfProducts = activeShelf === 'frequent' ? frequent
    : activeShelf === 'all' ? catalog.products
      : catalog.products.filter((product) => product.category_id === activeShelf);
  const inCart = Object.fromEntries(cart.map((line) => [line.product.id, line.quantity]));
  const canPay = !pendingSale && cart.length > 0 && q && !quote.error && q.items.length === cart.length;

  return (
    <div className={`pos-grid shows-${view}${cart.length ? '' : ' is-empty'}`}>
      <div className="segmented pos-views" role="group" aria-label="Show">
        <button type="button" aria-pressed={view === 'products'} onClick={() => showView('products')}><Icon name="tag" size={17} /> Products</button>
        <button type="button" aria-pressed={view === 'bill'} onClick={() => showView('bill')}>
          <Icon name="receipt" size={17} /> Bill{cart.length > 0 && <span className="tab-count">{cart.length}</span>}
        </button>
      </div>
      <section className="pos-main" aria-label="Current bill">
        <form className="pos-search" onSubmit={submitEntry} role="search">
          <label className="search-box pos-search-box">
            <Icon name="search" size={20} />
            <span className="visually-hidden">Scan a barcode or search products</span>
            <input ref={searchRef} autoFocus={!usesTouchInput()} value={entry} onChange={(event) => setEntry(event.target.value)} onKeyDown={onSearchKey}
              placeholder="Scan barcode or type a product (3*atta adds 3)" autoComplete="off"
              role="combobox" aria-expanded={results.length > 0} aria-controls="pos-results" aria-activedescendant={results.length ? `pos-result-${highlight}` : undefined} />
            <kbd>F2</kbd>
          </label>
          {results.length > 0 && (
            <ul className="pos-results" id="pos-results" role="listbox">
              {results.map((product, index) => (
                <li key={product.id} id={`pos-result-${index}`} role="option" aria-selected={index === highlight}
                  onMouseDown={(event) => { event.preventDefault(); addProduct(product, parseEntry(entry).quantity); setEntry(''); setResults([]); if (usesTouchInput()) searchRef.current?.blur(); }}
                  onMouseEnter={() => setHighlight(index)}>
                  <ProductThumb product={product} size={40} />
                  <span className="result-text">
                    <strong>{product.name}</strong>
                    <small>{[product.barcode, product.category_name, product.track_stock ? `${formatQuantity(product.stock, product.unit)} in stock` : null].filter(Boolean).join(' · ')}</small>
                  </span>
                  <span className="num">{formatMoney(product.price)}<small>/{product.unit}</small></span>
                </li>
              ))}
            </ul>
          )}
        </form>
        {openOrder && (
          <div className="order-banner" role="status">
            <Icon name="receipt" size={18} />
            <span>
              <strong>{openOrder.title}</strong>{' '}
              <small>Unpaid order · since {clock(openOrder.createdAt)}{openOrder.createdBy ? ` · opened by ${openOrder.createdBy}` : ''}</small>
            </span>
            <button type="button" className="text-button" disabled={savingOrder} onClick={() => saveOrder()}>Save and close</button>
          </div>
        )}
        {pendingSale && !paying && (
          <div className="pos-notice is-warning is-pending" role="status">
            <span>Unconfirmed payment of {formatMoney(pendingSale.payments.reduce((sum, payment) => sum + payment.amount, 0))}. Retry to recover the receipt before starting another sale.</span>
            <button type="button" className="secondary-button" onClick={() => submitSale(pendingSale).catch(() => {})}>Retry payment</button>
          </div>
        )}
        {notice && (
          <div className={`pos-notice is-${notice.tone}`} role="status">
            <span>{notice.text}</span>
            {notice.add && canEditProducts && (
              <button type="button" className="notice-action" onClick={() => { setNewProduct(notice.add); setNotice(null); }}>
                <Icon name="plus" size={15} /> Add it as a new product
              </button>
            )}
            {notice.add && !canEditProducts && <span> Ask a manager to add it.</span>}
            <button type="button" className="icon-button notice-dismiss" aria-label="Dismiss" onClick={() => setNotice(null)}><Icon name="close" size={16} /></button>
          </div>
        )}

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
                      autoFocus={!usesTouchInput() && focusLine === line.product.id} onQuantity={setQuantity} onRemove={removeLine} onDone={focusSearch} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="cart-empty">
              <span className="empty-icon"><Icon name="bag" size={22} /></span>
              <h2>New bill</h2>
              <p>Scan a barcode, type a product name, tap a product or use voice entry.</p>
              <button type="button" className="primary-button cart-empty-action" onClick={() => showView('products')}><Icon name="plus" size={16} /> Add products</button>
            </div>
          )}
        </div>

        <section className="admin-card shelf-card" aria-labelledby="quick-title">
          <div className="shelf-head">
            <h2 id="quick-title">Products</h2>
            <div className="shelf-tabs" role="tablist" aria-label="Product groups">
              {shelves.map((item) => (
                <button key={item.key} type="button" role="tab" aria-selected={item.key === activeShelf}
                  onClick={() => { setShelf(item.key); focusSearch(); }}>
                  {item.label}<span className="tab-count">{item.count}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="product-shelf" role="tabpanel">
            {canEditProducts && (
              <button type="button" className="product-tile is-add" onClick={() => setNewProduct({})}>
                <span className="tile-add-icon"><Icon name="plus" size={26} /></span>
                <span className="tile-name">New product</span>
              </button>
            )}
            {shelfProducts.map((product) => {
              const out = product.track_stock && product.stock <= 0;
              const qty = inCart[product.id];
              return (
                <button key={product.id} type="button" className={`product-tile${out ? ' is-out' : ''}${qty ? ' in-cart' : ''}`}
                  onClick={() => { addProduct(product); focusSearch(); }} aria-label={`Add ${product.name}, ${formatMoney(product.price)} per ${product.unit}`}>
                  <span className="tile-media">
                    <ProductThumb product={product} />
                    {out && <span className="tile-flag">Out of stock</span>}
                    {qty ? <span className="cart-badge">{formatQuantity(qty, product.unit)}</span> : null}
                  </span>
                  <span className="tile-name">{product.name}</span>
                  <span className="tile-price">{formatMoney(product.price)}<small>/{product.unit}</small></span>
                </button>
              );
            })}
          </div>
          {!shelfProducts.length && (
            <p className="admin-empty">{catalog.products.length ? 'No products in this group.' : canEditProducts ? 'No products yet. Tap “New product” to add your first one.' : 'No products yet. Ask a manager to add them.'}</p>
          )}
        </section>
        <AudioRecorder onItems={handleVoiceItems} onProcessingChange={setIsTranscribing} disabled={paying} />
      </section>

      <aside className="pos-side" aria-label="Payment">
        <div className="admin-card totals-card">
          <div className="totals-head">
            <h2>{openOrder ? `${openOrder.title} total` : 'Bill total'}</h2>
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
            {owing && (
              <p className="khata-note">
                Owes <strong>{formatMoney(owing.balance)}</strong> on khata
                <button type="button" className="text-button" onClick={() => setCollecting(owing)}>Collect</button>
              </p>
            )}
            {customer.phone && (
              <label className="field"><span>Name</span><input value={customer.name} maxLength={80} onChange={(event) => setCustomer({ ...customer, name: event.target.value })} /></label>
            )}
          </div>

          <button type="button" className="primary-button pay-button" disabled={!canPay || isTranscribing} onClick={() => setPaying(true)}>
            Take payment <kbd>F4</kbd>
          </button>
          <div className="pos-secondary-actions is-two">
            <button type="button" className="secondary-button" disabled={savingOrder || (!openOrder && !cart.length)}
              onClick={() => (openOrder ? saveOrder() : setNaming(naming === null ? '' : null))} aria-expanded={openOrder ? undefined : naming !== null}>
              {openOrder ? `Save ${openOrder.title}` : 'Save as order'}
            </button>
            <button type="button" className="secondary-button" onClick={() => { if (!showOrders) loadOrders(); setShowOrders(!showOrders); }} aria-expanded={showOrders}>
              Open orders{orders.length ? ` (${orders.length})` : ''}
            </button>
          </div>
          {naming !== null && !openOrder && (
            <form className="order-name-form" onSubmit={(event) => { event.preventDefault(); saveOrder(naming.trim()); }}>
              <label className="field">
                <span>Table or customer name (optional)</span>
                <input autoFocus value={naming} maxLength={40} placeholder="e.g. Table 3" onChange={(event) => setNaming(event.target.value)}
                  onKeyDown={(event) => { if (event.key === 'Escape') { setNaming(null); focusSearch(); } }} />
              </label>
              <button type="submit" className="primary-button" disabled={savingOrder}>Save</button>
              <button type="button" className="secondary-button" onClick={() => { setNaming(null); focusSearch(); }}>Cancel</button>
            </form>
          )}
          {showOrders && (
            <ul className="held-list order-list">
              {orders.length ? orders.map((order) => (
                <li key={order.id}>
                  <span>
                    <strong>{order.title}{order.total !== null ? ` · ${formatMoney(order.total)}` : ''}</strong>
                    <span className="order-items">{order.items.map((item) => `${formatQuantity(item.quantity, item.unit)} × ${item.name}`).join(', ') || 'No items yet'}</span>
                    <small>Since {clock(order.created_at)}{order.updated_by_name ? ` · last saved by ${order.updated_by_name}` : ''}</small>
                  </span>
                  <span className="order-actions">
                    <button type="button" className="text-button" onClick={() => openOrderInCart(order)}>{openOrder?.id === order.id ? 'Reload' : 'Open'}</button>
                    <button type="button" className="text-button danger-text" onClick={() => cancelOrder(order)}>Cancel</button>
                  </span>
                </li>
              )) : <li><small>No unpaid orders. Use “Save as order” to start a tab for a table or customer.</small></li>}
            </ul>
          )}
          <div className="pos-secondary-actions">
            <button type="button" className="secondary-button" disabled={!cart.length || !!openOrder} onClick={holdBill}>Hold <kbd>F8</kbd></button>
            <button type="button" className="secondary-button" disabled={!held.length} onClick={() => setShowHeld(!showHeld)} aria-expanded={showHeld}>
              Held bills{held.length ? ` (${held.length})` : ''}
            </button>
            {openOrder ? (
              <button type="button" className="secondary-button" onClick={() => { if (window.confirm(`Close ${openOrder.title} without saving changes? The order stays open.`)) clearBill(); }}>Close</button>
            ) : (
              <button type="button" className="secondary-button danger-text" disabled={!cart.length} onClick={() => { if (window.confirm('Clear this bill?')) clearBill(); }}>Clear</button>
            )}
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
          <ShiftPanel onDialogChange={onShiftDialog} refreshKey={shiftRefresh} />
        </div>
      </aside>

      {/* Phones: the total and the next step stay within thumb reach, above the tab bar. */}
      {cart.length > 0 ? (
        <div className="pos-action-bar">
          {view === 'products' ? (
            <button type="button" className="pos-bar-button" onClick={() => showView('bill')}>
              <span><small>{formatQuantity(itemCount, 'pcs')} {itemCount === 1 ? 'item' : 'items'}</small><strong>{formatMoney(q?.total ?? 0)}</strong></span>
              <span className="pos-bar-next">View bill <Icon name="arrow" size={18} /></span>
            </button>
          ) : (
            <>
              <span className="pos-bar-total"><small>Total</small><strong>{formatMoney(q?.total ?? 0)}</strong></span>
              <button type="button" className="primary-button" disabled={!canPay || isTranscribing} onClick={() => setPaying(true)}>Take payment</button>
            </>
          )}
        </div>
      ) : view === 'products' && orders.length > 0 && (
        <div className="pos-action-bar">
          <button type="button" className="pos-bar-button is-quiet" onClick={() => { setNotice(null); setShowOrders(true); showView('bill'); }}>
            <span><strong>{orders.length} open {orders.length === 1 ? 'order' : 'orders'}</strong></span>
            <span className="pos-bar-next">View <Icon name="arrow" size={18} /></span>
          </button>
        </div>
      )}

      <ProductDialog product={newProduct ? 'new' : null} initial={newProduct || undefined} categories={catalog.categories}
        onClose={() => { setNewProduct(null); focusSearch(); }}
        onSaved={(product) => {
          setNewProduct(null);
          loadCatalog();
          if (product?.active) addProduct(product);
          setEntry('');
          setResults([]);
          focusSearch();
        }} />
      <CollectDialog customer={collecting} onClose={() => { setCollecting(null); focusSearch(); }}
        onCollected={() => { setCollecting(null); setShiftRefresh((count) => count + 1); focusSearch(); }} />
      <PaymentDialog open={paying} total={q?.total ?? 0} error={saleError} customer={customer} onClose={() => { setPaying(false); setSaleError(''); focusSearch(); }} onConfirm={completeSale} />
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
