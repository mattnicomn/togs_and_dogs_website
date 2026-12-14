import React, { useEffect, useState } from 'react';
import { getClientQuote, acceptClientQuote, declineClientQuote } from '../api/client';
import { centsToDollars } from '../utils/quoteMoney';

/**
 * R2: client view of the quote for one booking, with Accept / Decline.
 *
 * - Reads GET /client/quotes/{id}. A 404 means there is no quote the client can see
 *   yet (a DRAFT is never shown).
 * - Accept/Decline are offered only for a SENT quote and send only the revision the
 *   client is looking at, so a quote changed by the business returns 409 and is
 *   reloaded instead of being accepted.
 * - No client_id is ever sent; the server resolves the client from the session.
 */
const PAYMENT_LABELS = {
  NONE: 'No payment is needed before your visits.',
  DEPOSIT: 'A deposit is needed before your visits are confirmed.',
  FULL: 'Full payment is needed before your visits are confirmed.',
};

const formatWhen = (iso) => {
  if (typeof iso !== 'string' || !iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
};

const loadQuote = (requestId) =>
  new Promise((resolve) => resolve(getClientQuote(requestId)))
    .then((quote) => ({ state: 'ready', quote }))
    .catch((err) => (err?.status === 404
      ? { state: 'none', quote: null }
      : { state: 'error', quote: null }));

const ClientQuotePanel = ({ requestId, onChanged }) => {
  const [state, setState] = useState('loading');
  const [quote, setQuote] = useState(null);
  const [confirming, setConfirming] = useState(null); // 'accept' | 'decline' | null
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    let active = true;
    loadQuote(requestId).then((res) => {
      if (!active) return;
      setQuote(res.quote);
      setState(res.state);
    });
    return () => { active = false; };
  }, [requestId]);

  const reload = () => {
    setState('loading');
    return loadQuote(requestId).then((res) => {
      setQuote(res.quote);
      setState(res.state);
    });
  };

  const submit = async (kind) => {
    if (!quote || busy) return;
    setBusy(true);
    setMessage(null);
    try {
      if (kind === 'accept') {
        await acceptClientQuote(requestId, quote.quote_revision);
        setMessage({ type: 'success', text: 'Thank you! You accepted this quote. We will confirm your booking shortly.' });
      } else {
        await declineClientQuote(requestId, quote.quote_revision, reason);
        setMessage({ type: 'info', text: 'You declined this quote. We will be in touch.' });
      }
      setConfirming(null);
      setReason('');
      await reload();
      onChanged?.();
    } catch (err) {
      if (err?.status === 409) {
        setMessage({ type: 'warning', text: 'This quote was just updated. Please review the latest version below.' });
        setConfirming(null);
        await reload();
      } else if (err?.status === 401) {
        setMessage({ type: 'error', text: 'Your session has ended. Please sign in again.' });
      } else {
        setMessage({ type: 'error', text: 'Something went wrong. Please try again.' });
      }
    } finally {
      setBusy(false);
    }
  };

  if (state === 'loading') {
    return <div className="client-quote-panel" data-testid="client-quote-loading"><p className="quote-muted">Loading quote…</p></div>;
  }
  if (state === 'none' || (state === 'ready' && (!quote || quote.quote_status === 'NOT_REQUIRED' || quote.quote_status === 'DRAFT'))) {
    return (
      <div className="client-quote-panel" data-testid="client-quote-none">
        <p className="quote-muted">Your quote is not ready yet. We will let you know when it is.</p>
      </div>
    );
  }
  if (state === 'error') {
    return (
      <div className="client-quote-panel" data-testid="client-quote-error" role="alert">
        <p>We couldn&apos;t load your quote.</p>
        <button type="button" className="button-secondary btn-small" onClick={reload}>Try again</button>
      </div>
    );
  }

  const status = String(quote.quote_status || '').toUpperCase();
  const currency = quote.currency || 'USD';
  const requirement = String(quote.payment_requirement || 'NONE').toUpperCase();

  return (
    <section className="client-quote-panel" data-testid="client-quote-panel" aria-label="Your quote">
      <div className="quote-header">
        <h5 style={{ margin: 0 }}>Your quote</h5>
        <span className={`quote-chip quote-chip--${status.toLowerCase()}`} data-testid="client-quote-status">
          {status === 'SENT' ? 'Waiting for your reply' : status === 'ACCEPTED' ? 'Accepted' : status === 'DECLINED' ? 'Declined' : 'Updated'}
        </span>
      </div>
      <p className="quote-amount" data-testid="client-quote-amount">
        ${centsToDollars(quote.quote_amount_cents)} <span className="quote-muted">{currency}</span>
      </p>
      <p className="quote-muted">{PAYMENT_LABELS[requirement] || PAYMENT_LABELS.NONE}</p>
      {requirement === 'DEPOSIT' && Number(quote.deposit_amount_cents) > 0 && (
        <p className="quote-muted">Deposit: ${centsToDollars(quote.deposit_amount_cents)} {currency}</p>
      )}
      {quote.quote_notes_client && <p className="quote-note">{quote.quote_notes_client}</p>}

      {message && (
        <p className={`quote-message quote-message--${message.type}`} role={message.type === 'error' ? 'alert' : 'status'}>
          {message.text}
        </p>
      )}

      {status === 'ACCEPTED' && (
        <p className="quote-muted" data-testid="client-quote-accepted">
          You accepted this quote{formatWhen(quote.quote_accepted_at) ? ` on ${formatWhen(quote.quote_accepted_at)}` : ''}.
        </p>
      )}

      {status === 'SENT' && confirming === null && (
        <div className="quote-actions">
          <button type="button" className="button-primary btn-small" onClick={() => setConfirming('accept')} disabled={busy}>
            Accept Quote
          </button>
          <button type="button" className="button-secondary btn-small" onClick={() => setConfirming('decline')} disabled={busy}>
            Decline
          </button>
        </div>
      )}

      {status === 'SENT' && confirming === 'accept' && (
        <div className="quote-confirm" role="group" aria-label="Confirm accept">
          <p>Accept this quote for ${centsToDollars(quote.quote_amount_cents)} {currency}?</p>
          <div className="quote-actions">
            <button type="button" className="button-primary btn-small" onClick={() => submit('accept')} disabled={busy}>
              {busy ? 'Accepting…' : 'Yes, accept'}
            </button>
            <button type="button" className="button-secondary btn-small" onClick={() => setConfirming(null)} disabled={busy}>
              Not now
            </button>
          </div>
        </div>
      )}

      {status === 'SENT' && confirming === 'decline' && (
        <div className="quote-confirm" role="group" aria-label="Confirm decline">
          <label htmlFor={`decline-reason-${requestId}`}>Reason (optional)</label>
          <textarea id={`decline-reason-${requestId}`} rows="2" maxLength={500} value={reason}
            onChange={(e) => setReason(e.target.value)} />
          <div className="quote-actions">
            <button type="button" className="button-primary btn-small" onClick={() => submit('decline')} disabled={busy}>
              {busy ? 'Sending…' : 'Decline quote'}
            </button>
            <button type="button" className="button-secondary btn-small" onClick={() => setConfirming(null)} disabled={busy}>
              Back
            </button>
          </div>
        </div>
      )}
    </section>
  );
};

export default ClientQuotePanel;
