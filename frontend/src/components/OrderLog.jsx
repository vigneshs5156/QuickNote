import { useEffect, useState } from 'react';
import { fetchOrders } from '../services/api';
import Icon from './Icon';

export default function OrderLog({ refreshTrigger }) {
  const [orders, setOrders] = useState([]);
  const [status, setStatus] = useState('loading');
  const [isOpen, setIsOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    fetchOrders()
      .then((data) => {
        if (!active) return;
        setOrders(data.orders || []);
        setStatus('ready');
      })
      .catch(() => {
        if (active) setStatus('error');
      });
    return () => { active = false; };
  }, [isOpen, refreshTrigger, attempt]);

  const grandTotal = orders.reduce((sum, order) => sum + order.total, 0);

  return (
    <section className="history-card" aria-labelledby="history-title">
      <h2 id="history-title">
        <button type="button" className="history-toggle" onClick={() => { if (!isOpen) setStatus('loading'); setIsOpen(!isOpen); }} aria-expanded={isOpen} aria-controls="history-content">
          <Icon name="history" size={19} /> Order history
          <span className="history-chevron"><Icon name="chevron" size={17} /></span>
        </button>
      </h2>
      <div id="history-content" hidden={!isOpen}>
        {isOpen && status === 'loading' && <p className="history-message" role="status">Loading orders…</p>}
        {isOpen && status === 'error' && (
          <div className="history-message" role="status">
            Could not load orders.
            <button className="text-button" type="button" onClick={() => { setStatus('loading'); setAttempt((count) => count + 1); }}>Try again</button>
          </div>
        )}
        {isOpen && status === 'ready' && (
          orders.length ? (
            <>
              <ul className="history-list">
                {[...orders].reverse().map((order) => (
                  <li key={order.id}>
                    <div className="history-order-heading">
                      <strong>Order #{order.id}</strong>
                      <strong>₹{order.total}</strong>
                    </div>
                    {order.created_at && <time dateTime={order.created_at}>{new Date(order.created_at).toLocaleString()}</time>}
                    <ul className="history-dishes">
                      {order.items.map((item, index) => <li key={index}><span>{item.quantity} × {item.name}</span><span>₹{item.total}</span></li>)}
                    </ul>
                  </li>
                ))}
              </ul>
              <div className="history-total"><span>Total across orders</span><strong>₹{grandTotal}</strong></div>
            </>
          ) : <p className="history-message">No orders submitted yet.</p>
        )}
      </div>
    </section>
  );
}
