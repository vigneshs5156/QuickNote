// Readable text for activity-log entries (the store's own log and the platform admin log).

export const ACTION_LABELS = {
  'store.setup': 'Store set up', 'store.created': 'Store created', 'settings.updated': 'Settings changed',
  'user.created': 'Staff added', 'user.updated': 'Staff changed', 'user.password_changed': 'Password changed',
  'user.password_reset_by_email': 'Password reset with an emailed code', 'user.email_changed': 'Recovery email changed',
  'bill.void': 'Bill cancelled', 'bill.discount': 'Discount given', 'bill.returned': 'Items returned (credit note)',
  'store.exported': 'All data downloaded',
  'shift.opened': 'Shift opened', 'shift.closed': 'Shift closed',
  'order.cancelled': 'Unpaid order cancelled',
  'product.created': 'Product added', 'product.updated': 'Product changed', 'product.hidden': 'Product hidden',
  'product.deleted': 'Product deleted', 'product.import': 'Products imported', 'stock.adjusted': 'Stock adjusted',
  'product.image_changed': 'Photo changed', 'product.image_removed': 'Photo removed', 'product.tracking_started': 'Stock tracking started',
  'customer.created': 'Customer added', 'customer.updated': 'Customer changed',
  // Done by QuickNote support, shown in the store's log
  'support.store_suspended': 'Store suspended by support', 'support.store_reactivated': 'Store reactivated by support',
  'support.password_reset': 'Password reset by support', 'support.plan_set': 'Plan set by support',
  'subscription.paid': 'Plan paid for',
  // Platform admin log
  'admin.signed_in': 'Signed in', 'admin.reset_code_sent': 'Asked for a password reset code',
  'admin.password_reset': 'Reset own password with an emailed code', 'store.suspended': 'Suspended store', 'store.reactivated': 'Reactivated store',
  'store.notes_changed': 'Changed notes', 'user.password_reset': 'Reset a password',
  'payment.recorded': 'Recorded a payment', 'plan.set': 'Set a store\'s plan', 'plan.created': 'Added a plan', 'plan.updated': 'Changed a plan',
};

export const actionLabel = (action) => ACTION_LABELS[action] || action;

const MONEY_KEYS = ['total', 'discount', 'subtotal', 'price', 'refund', 'opening_cash', 'expected', 'counted', 'difference'];

/** {"reason": "Unpaid"} → "reason: Unpaid" */
export function describeDetail(detail) {
  try {
    const data = JSON.parse(detail);
    return Object.entries(data).map(([key, value]) => {
      let text = typeof value === 'object' ? JSON.stringify(value) : String(value);
      if (MONEY_KEYS.includes(key) && typeof value === 'number') text = `₹${(value / 100).toFixed(2)}`;
      return `${key.replaceAll('_', ' ')}: ${text}`;
    }).join(' · ');
  } catch {
    return detail;
  }
}
