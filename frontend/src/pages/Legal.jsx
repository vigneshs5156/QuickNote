import { useEffect, useState } from 'react';
import { api } from '../services/api';

/**
 * Terms of service, privacy policy and refund policy, at #/legal/terms, #/legal/privacy and #/legal/refunds.
 * Open to everyone (Razorpay and app stores ask for them before going live). The company's name and contact
 * details come from the server's settings (COMPANY_NAME, SUPPORT_EMAIL…).
 */
const PAGES = {
  terms: { title: 'Terms of service', Body: Terms },
  privacy: { title: 'Privacy policy', Body: Privacy },
  refunds: { title: 'Cancellation and refund policy', Body: Refunds },
};

const UPDATED = '27 December 2026';

export default function Legal({ page }) {
  const [info, setInfo] = useState({ company_name: 'QuickNote', support_email: '', support_phone: '', address: '', jurisdiction: 'India' });
  useEffect(() => { api.service().then(setInfo).catch(() => {}); }, []);
  const { title, Body } = PAGES[page] || PAGES.terms;
  useEffect(() => { document.title = `${title} · ${info.company_name}`; }, [title, info.company_name]);

  return (
    <main className="legal-page">
      <nav className="legal-nav" aria-label="Policies">
        <a href="#/">← Back to the app</a>
        {Object.entries(PAGES).map(([id, entry]) => (
          <a key={id} href={`#/legal/${id}`} aria-current={id === page ? 'page' : undefined}>{entry.title}</a>
        ))}
      </nav>
      <article className="legal-body">
        <h1>{title}</h1>
        <p className="legal-updated">Last updated {UPDATED}</p>
        <Body info={info} />
        <h2>Contact</h2>
        <p>
          {info.company_name}{info.address ? `, ${info.address}` : ''}.<br />
          {info.support_email && <>Email: <a href={`mailto:${info.support_email}`}>{info.support_email}</a><br /></>}
          {info.support_phone && <>Phone: {info.support_phone}</>}
        </p>
      </article>
    </main>
  );
}

function Terms({ info }) {
  const us = info.company_name;
  return (
    <>
      <p>These terms are an agreement between {us} ("we") and the business that creates a store on the service ("you"). By creating a store or using the service you accept them on behalf of your business.</p>
      <h2>1. The service</h2>
      <p>{us} provides billing software for shops: billing and receipts, GST calculation, stock, customers, staff accounts and reports, used through a web browser. Features available to you depend on your plan.</p>
      <h2>2. Your account</h2>
      <ul>
        <li>You must give correct business details, including your GSTIN if you are registered for GST.</li>
        <li>You are responsible for your staff accounts and for keeping passwords secret. Tell us at once if you think an account has been misused.</li>
        <li>You are responsible for the prices, tax rates, HSN codes and other details you enter, and for the invoices and returns you file. The service calculates GST from what you enter; check your returns with your accountant.</li>
      </ul>
      <h2>3. Plans, trial and payment</h2>
      <ul>
        <li>New stores get a free trial. After it, you can choose a paid plan or keep using the Free plan within its limits.</li>
        <li>Paid plans are charged in advance for a month or a year. Prices include GST and are shown on the Plan page before you pay.</li>
        <li>If a paid plan is not renewed, your store moves to the Free plan after a short grace period. Your data is kept.</li>
        <li>We may change plan prices with at least 30 days' notice. Changes apply from your next renewal.</li>
      </ul>
      <h2>4. Acceptable use</h2>
      <p>Do not use the service for anything unlawful, to issue false invoices, to attempt to reach other stores' data, or in a way that harms the service or other users. We may suspend a store that does, or that has an unpaid balance, after telling you why.</p>
      <h2>5. Your data</h2>
      <p>The data you enter belongs to you. You can download all of it at any time from Settings → Your data. We process it only to provide the service, as described in our <a href="#/legal/privacy">privacy policy</a>.</p>
      <h2>6. Availability</h2>
      <p>We work to keep the service running and back up data every day, but we cannot promise it will never be interrupted. Keep a copy of important records using the data download.</p>
      <h2>7. Liability</h2>
      <p>To the extent the law allows, our total liability for any claim is limited to the fees you paid us in the 12 months before it arose, and we are not liable for indirect losses such as lost profits.</p>
      <h2>8. Ending the agreement</h2>
      <p>You can stop using the service at any time. Ask us to close your store and we will delete its data as the privacy policy describes. We may end the service for your store with 30 days' notice, or at once for a serious breach of these terms.</p>
      <h2>9. Law</h2>
      <p>These terms are governed by the laws of India. Courts in {info.jurisdiction} have jurisdiction.</p>
    </>
  );
}

function Privacy({ info }) {
  const us = info.company_name;
  return (
    <>
      <p>This policy explains what personal data {us} handles, why, and your rights under India's Digital Personal Data Protection Act, 2023.</p>
      <h2>Two kinds of data</h2>
      <ul>
        <li><strong>Store accounts.</strong> For the business owner and staff: names, usernames, the store's address, phone and GSTIN. We are responsible for this data.</li>
        <li><strong>Data stores keep about their customers.</strong> Phone numbers and names entered at the billing counter, and what they bought. The store decides what to collect and is responsible for it; we process it only on the store's instructions, to provide the service.</li>
      </ul>
      <h2>What we use data for</h2>
      <ul>
        <li>Running the service: signing in, billing, receipts, reports and support.</li>
        <li>Taking payment for plans (through Razorpay, which handles card and UPI details; we never see full card numbers).</li>
        <li>Keeping the service secure: activity logs, preventing misuse.</li>
        <li>Voice entry: when a cashier uses it, the recording is sent to a speech recognition provider to turn it into text. Recordings are not stored by us.</li>
      </ul>
      <p>We do not sell personal data or use stores' customer data for advertising.</p>
      <h2>Who we share it with</h2>
      <p>Only service providers that help us run the service (hosting, backups, payment processing, speech recognition, error tracking), under contracts that limit their use of it, and authorities where the law requires.</p>
      <h2>How long we keep it</h2>
      <p>While the store's account is open. Tax law requires invoices to be kept for at least 8 years; after a store closes we keep its billing records for that period unless the store downloads and asks us to delete them, and delete other data within 90 days. Backups are overwritten within 30 days.</p>
      <h2>Security</h2>
      <p>Connections are encrypted, passwords are stored only as secure hashes, each store's data is kept apart from every other store's, and access by our staff is logged in the store's activity log.</p>
      <h2>Your rights</h2>
      <p>You can ask to see, correct or delete your personal data, or withdraw consent. Store owners can download all their store's data from Settings. A store's customers should contact the store first; we will help the store respond. You can also complain to the Data Protection Board of India.</p>
      <h2>Grievance officer</h2>
      <p>Write to {info.support_email ? <a href={`mailto:${info.support_email}`}>{info.support_email}</a> : 'our support email'} with "Privacy" in the subject. We reply within 30 days.</p>
    </>
  );
}

function Refunds({ info }) {
  return (
    <>
      <p>This policy covers payments to {info.company_name} for plans. Refunds and returns of goods a shop sells to its own customers are a matter between the shop and its customers.</p>
      <h2>Trial first</h2>
      <p>Every new store gets a free trial with all features, so you can be sure the service suits you before paying.</p>
      <h2>Cancelling</h2>
      <p>Plans don't renew by themselves: simply don't pay for the next period. Your store keeps the paid plan until the end of the period you paid for, then moves to the Free plan. Your data is kept.</p>
      <h2>Refunds</h2>
      <ul>
        <li>If you ask within 7 days of your first payment for a plan, we refund it in full.</li>
        <li>If you were charged twice or charged the wrong amount, we refund the difference.</li>
        <li>Otherwise, payments for a period that has started are not refunded, but switching plans carries the unused part of your current plan over to the new one.</li>
      </ul>
      <p>Refunds go back to the original payment method within 5–7 working days of approval.</p>
      <h2>How to ask</h2>
      <p>Contact us using the details below with your store code and the payment date.</p>
    </>
  );
}
