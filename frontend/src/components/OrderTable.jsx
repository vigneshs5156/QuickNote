import Icon from './Icon';

export default function OrderTable({
  items, itemCount, onQuantityChange, onDeleteItem, onSubmit, isSubmitting, isTranscribing, error, lastOrder,
}) {
  const total = items.reduce((sum, item) => sum + item.total, 0);

  return (
    <section className="order-card" id="current-order" aria-labelledby="order-title">
      <div className="order-heading">
        <span className="section-icon"><Icon name="receipt" size={21} /></span>
        <div>
          <h2 id="order-title">Current order</h2>
          <p aria-live="polite">{itemCount} {itemCount === 1 ? 'item' : 'items'}</p>
        </div>
      </div>

      {lastOrder && !items.length && (
        <div className="order-confirmation" role="status">
          <Icon name="check" size={18} /> Order #{lastOrder.id} submitted · ₹{lastOrder.total}
        </div>
      )}

      {items.length ? (
        <ul className="order-items">
          {items.map((item, index) => (
            <li className="order-item" key={item.name}>
              <div className="order-item-name">
                <h3>{item.name}</h3>
                {item.price === 0
                  ? <p className="order-match-warning">Check menu match</p>
                  : <p>₹{item.price} each</p>}
              </div>
              <strong className="line-total">₹{item.total}</strong>
              <div className="item-controls">
                <div className="stepper" role="group" aria-label={`${item.name} quantity`}>
                  <button type="button" className="decrease-button" onClick={() => onQuantityChange(index, -1)} disabled={isSubmitting || item.quantity <= 1} aria-label={`Decrease ${item.name} quantity`}><Icon name="minus" size={17} /></button>
                  <span className="stepper-count">{item.quantity}</span>
                  <button type="button" className="increase-button" onClick={() => onQuantityChange(index, 1)} disabled={isSubmitting} aria-label={`Increase ${item.name} quantity`}><Icon name="plus" size={17} /></button>
                </div>
                <button type="button" className="remove-button" onClick={() => onDeleteItem(index)} disabled={isSubmitting} aria-label={`Remove ${item.name}`}><Icon name="close" size={17} /></button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="order-empty">
          <span className="empty-icon"><Icon name="bag" size={29} /></span>
          <h3>Your order is empty</h3>
          <p>Record an order or choose a dish from the menu.</p>
          <a href="#menu">Browse menu <Icon name="arrow" size={15} /></a>
        </div>
      )}

      <div className="order-footer">
        <div className="total-row"><span>Total</span><strong>₹{total}</strong></div>
        {error && <p className="order-error" role="alert">{error}</p>}
        <button type="button" className="submit-button" onClick={onSubmit} disabled={!items.length || isSubmitting || isTranscribing}>
          {isSubmitting ? 'Submitting…' : isTranscribing ? 'Processing recording…' : 'Submit order'}
          {isSubmitting ? <span className="spinner" aria-hidden="true" /> : <Icon name="arrow" size={18} />}
        </button>
      </div>
    </section>
  );
}
