import { useState } from 'react';
import MenuSidebar from './components/MenuSidebar';
import AudioRecorder from './components/AudioRecorder';
import OrderTable from './components/OrderTable';
import OrderLog from './components/OrderLog';
import Icon from './components/Icon';
import { submitOrder } from './services/api';

export default function App() {
  const [items, setItems] = useState([]);
  const [lastOrder, setLastOrder] = useState(null);
  const [orderError, setOrderError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);

  function addItems(newItems) {
    setOrderError('');
    setItems((previous) => {
      const merged = [...previous];
      for (const item of newItems) {
        const index = merged.findIndex((entry) => entry.name.toLowerCase() === item.name.toLowerCase());
        if (index === -1) {
          merged.push(item);
        } else {
          const quantity = merged[index].quantity + item.quantity;
          merged[index] = { ...merged[index], quantity, total: quantity * merged[index].price };
        }
      }
      return merged;
    });
  }

  function changeQuantity(index, delta) {
    setOrderError('');
    setItems((previous) => previous.map((item, itemIndex) => {
      if (itemIndex !== index) return item;
      const quantity = Math.max(1, item.quantity + delta);
      return { ...item, quantity, total: quantity * item.price };
    }));
  }

  function removeItem(index) {
    setOrderError('');
    setItems((previous) => previous.filter((_, itemIndex) => itemIndex !== index));
  }

  async function handleSubmit() {
    if (!items.length || isSubmitting || isTranscribing) return;
    setIsSubmitting(true);
    setOrderError('');
    try {
      const order = await submitOrder(items);
      setLastOrder(order);
      setItems([]);
    } catch {
      setOrderError('Could not submit the order. Your items are still here. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  }

  const itemCount = items.reduce((sum, item) => sum + item.quantity, 0);

  return (
    <>
      <header className="site-header">
        <div className="header-inner">
          <a href="#top" className="brand"><span className="brand-mark"><Icon name="mic" size={18} /></span>QuickNote</a>
          <nav aria-label="Ordering">
            <a href="#menu" className="nav-menu">Menu</a>
            <a href="#current-order" className="nav-order"><Icon name="bag" size={17} /> Order <span className="nav-count">{itemCount}</span></a>
          </nav>
        </div>
      </header>

      <main className="workspace" id="top">
        <div className="page-heading">
          <h1>New order</h1>
          <p>Speak your order or add items from the menu.</p>
        </div>

        <div className="workspace-grid">
          <div className="ordering-column">
            <AudioRecorder
              onItems={addItems}
              onProcessingChange={setIsTranscribing}
              disabled={isSubmitting}
              submittedOrderId={lastOrder?.id}
            />
            <MenuSidebar
              items={items}
              disabled={isSubmitting}
              refreshTrigger={lastOrder?.id}
              onAdd={(item) => addItems([{ ...item, quantity: 1, total: item.price }])}
            />
          </div>

          <div className="summary-column">
            <OrderTable
              items={items}
              itemCount={itemCount}
              onQuantityChange={changeQuantity}
              onDeleteItem={removeItem}
              onSubmit={handleSubmit}
              isSubmitting={isSubmitting}
              isTranscribing={isTranscribing}
              error={orderError}
              lastOrder={lastOrder}
            />
            <OrderLog refreshTrigger={lastOrder?.id} />
          </div>
        </div>
      </main>
    </>
  );
}
