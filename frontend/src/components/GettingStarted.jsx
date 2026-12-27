import { useEffect, useState } from 'react';
import Icon from './Icon';
import { api } from '../services/api';

/** A new store's setup checklist, for owners, until every step is done or they hide it. Reloads when the page
 * changes, so ticking a step off shows straight away. */
export default function GettingStarted({ storeCode, pageId }) {
  const key = `quicknote-setup-hidden-${storeCode}`;
  const [hidden, setHidden] = useState(() => localStorage.getItem(key) === '1');
  const [progress, setProgress] = useState(null);
  useEffect(() => {
    if (hidden) return;
    api.setupProgress().then(setProgress).catch(() => {});
  }, [hidden, pageId]);
  if (hidden || !progress) return null;

  const steps = [
    { done: progress.recovery_email, text: 'Add a recovery email, in case you forget your password', href: '#/settings' },
    { done: progress.store_details, text: 'Add the store address and phone for receipts', href: '#/settings' },
    { done: progress.gstin, text: 'Add your GSTIN, if you are registered for GST', href: '#/settings' },
    { done: progress.products >= 5, text: progress.products ? `Add your products (${progress.products} so far; import a CSV for many)` : 'Add your products, or import them from a CSV', href: '#/products' },
    { done: progress.products > 0 && progress.hsn_missing === 0, text: progress.hsn_missing ? `Add HSN codes for GST returns (${progress.hsn_missing} missing)` : 'Add HSN codes for GST returns', href: '#/products' },
    { done: progress.staff > 0, text: 'Add a cashier or manager account', href: '#/staff' },
    { done: progress.bills > 0, text: 'Make your first bill', href: '#/pos' },
  ];
  const done = steps.filter((step) => step.done).length;
  if (done === steps.length) return null;

  return (
    <section className="getting-started" aria-label="Getting started">
      <div className="getting-started-head">
        <strong>Getting started · {done} of {steps.length} done</strong>
        <button type="button" className="text-button" onClick={() => { localStorage.setItem(key, '1'); setHidden(true); }}>Hide</button>
      </div>
      <ol>
        {steps.map((step) => (
          <li key={step.text} className={step.done ? 'is-done' : ''}>
            <Icon name={step.done ? 'check' : 'arrow'} size={15} />
            {step.done ? <span>{step.text}</span> : <a href={step.href}>{step.text}</a>}
          </li>
        ))}
      </ol>
    </section>
  );
}
