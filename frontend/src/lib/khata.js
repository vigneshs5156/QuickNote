import { formatMoney } from './format';

/** A polite WhatsApp reminder of what's owed. */
export function reminderLink(customer, storeName) {
  const digits = customer.phone.replace(/\D/g, '');
  const phone = digits.length === 10 ? `91${digits}` : digits;
  const text = `Namaste${customer.name ? ` ${customer.name}` : ''}, a friendly reminder from ${storeName}: your khata balance is ${formatMoney(customer.balance)}. You can pay at the counter or by UPI. Thank you!`;
  return `https://wa.me/${phone}?text=${encodeURIComponent(text)}`;
}
