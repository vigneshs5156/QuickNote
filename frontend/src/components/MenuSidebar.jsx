import { useEffect, useState } from 'react';
import { fetchMenu } from '../services/api';
import Icon from './Icon';

export default function MenuSidebar({ items, disabled, onAdd, refreshTrigger }) {
  const [menuItems, setMenuItems] = useState([]);
  const [frequentlyOrdered, setFrequentlyOrdered] = useState([]);
  const [query, setQuery] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState('loading');

  useEffect(() => {
    let active = true;
    fetchMenu()
      .then((data) => {
        if (!active) return;
        setMenuItems(data.items || []);
        setFrequentlyOrdered(data.frequently_ordered || []);
        setStatus('ready');
      })
      .catch(() => {
        if (active) setStatus((previous) => previous === 'ready' ? previous : 'error');
      });
    return () => { active = false; };
  }, [attempt, refreshTrigger]);

  const search = query.trim().toLowerCase();
  const visibleItems = menuItems.filter((item) => item.name.toLowerCase().includes(search));
  const quantities = new Map(items.map((item) => [item.name.toLowerCase(), item.quantity]));
  const renderItem = (item) => (
    <MenuItem
      key={item.name}
      item={item}
      quantity={quantities.get(item.name.toLowerCase())}
      disabled={disabled}
      onAdd={onAdd}
    />
  );

  return (
    <section className="menu-section" id="menu" aria-labelledby="menu-title">
      <div className="menu-heading">
        <h2 id="menu-title">Browse menu</h2>
        <label className="search-box">
          <Icon name="search" size={18} />
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search dishes" aria-label="Search dishes" />
        </label>
      </div>

      {status === 'loading' && <div className="menu-message" role="status">Loading menu…</div>}
      {status === 'error' && (
        <div className="menu-message" role="status">
          Could not load the menu.
          <button className="text-button" type="button" onClick={() => { setStatus('loading'); setAttempt((count) => count + 1); }}>Try again</button>
        </div>
      )}
      {status === 'ready' && !search && frequentlyOrdered.length > 0 && (
        <section className="frequent-menu" aria-labelledby="frequent-menu-title">
          <h3 id="frequent-menu-title"><Icon name="history" size={17} /> Frequently ordered</h3>
          <ul className="menu-grid frequent-menu-grid">
            {frequentlyOrdered.map(renderItem)}
          </ul>
        </section>
      )}
      {status === 'ready' && (
        visibleItems.length ? (
          <ul className="menu-grid">{visibleItems.map(renderItem)}</ul>
        ) : <div className="menu-message" role="status">{search ? 'No dishes match your search.' : 'The menu is empty.'}</div>
      )}
    </section>
  );
}

function MenuItem({ item, quantity, disabled, onAdd }) {
  return (
    <li className="menu-item">
      <div className="dish-info">
        <p className="dish-name">{item.name}</p>
        <p className="dish-price">₹{item.price}{Boolean(quantity) && <span className="dish-quantity">{quantity} in order</span>}</p>
      </div>
      <button type="button" className="add-button" aria-label={`Add ${item.name}`} onClick={() => onAdd(item)} disabled={disabled}>
        <Icon name="plus" size={18} />
      </button>
    </li>
  );
}
