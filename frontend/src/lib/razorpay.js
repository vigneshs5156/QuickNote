// Razorpay's checkout window. The script is loaded only when someone pays.

const SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js';
let loading = null;

function load() {
  if (window.Razorpay) return Promise.resolve();
  loading ||= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = SCRIPT;
    script.onload = resolve;
    script.onerror = () => {
      loading = null;
      reject(new Error('Could not open the payment window. Check the internet connection and try again.'));
    };
    document.body.appendChild(script);
  });
  return loading;
}

/**
 * Open the checkout for an order from /subscription/checkout.
 * Resolves with Razorpay's signed response when paid, or null when the window is closed without paying
 * (a failed attempt can be retried inside the window, so failures alone don't end it).
 */
export async function payWithRazorpay(order) {
  await load();
  return new Promise((resolve) => {
    const checkout = new window.Razorpay({
      key: order.key_id,
      order_id: order.order_id,
      amount: order.amount,
      currency: order.currency,
      name: 'QuickNote',
      description: order.description,
      prefill: { name: order.owner_name, contact: order.phone },
      notes: { store: order.store_name },
      theme: { color: '#B54B22' },
      handler: resolve,
      modal: { ondismiss: () => resolve(null) },
    });
    checkout.open();
  });
}
