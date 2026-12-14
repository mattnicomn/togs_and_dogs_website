import { describe, test, expect, beforeEach, vi } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ClientQuotePanel from '../src/components/ClientQuotePanel.jsx';
import { getClientQuote, acceptClientQuote, declineClientQuote } from '../src/api/client';

vi.mock('../src/api/client', () => ({
  getClientQuote: vi.fn(),
  acceptClientQuote: vi.fn(),
  declineClientQuote: vi.fn(),
}));

const httpError = (status, message = 'error') => Object.assign(new Error(message), { status });

const sentQuote = (overrides = {}) => ({
  request_id: 'req-1', quote_status: 'SENT', quote_revision: 3, quote_amount_cents: 12500,
  currency: 'USD', payment_requirement: 'NONE', quote_notes_client: 'Two walks a day.',
  ...overrides,
});

describe('R2 ClientQuotePanel', () => {
  beforeEach(() => vi.resetAllMocks());

  test('404 means no client-visible quote yet; no buttons', async () => {
    getClientQuote.mockRejectedValue(httpError(404));
    render(<ClientQuotePanel requestId="req-1" />);
    expect(await screen.findByTestId('client-quote-none')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /accept/i })).not.toBeInTheDocument();
  });

  test('a DRAFT is never shown as a quote', async () => {
    getClientQuote.mockResolvedValue(sentQuote({ quote_status: 'DRAFT' }));
    render(<ClientQuotePanel requestId="req-1" />);
    expect(await screen.findByTestId('client-quote-none')).toBeInTheDocument();
    expect(screen.queryByTestId('client-quote-amount')).not.toBeInTheDocument();
  });

  test('a SENT quote shows amount, note and accept/decline', async () => {
    getClientQuote.mockResolvedValue(sentQuote());
    render(<ClientQuotePanel requestId="req-1" />);
    expect(await screen.findByTestId('client-quote-amount')).toHaveTextContent('$125.00');
    expect(screen.getByText('Two walks a day.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Accept Quote' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Decline' })).toBeEnabled();
  });

  test('accept asks for confirmation and sends only the revision the client saw', async () => {
    getClientQuote.mockResolvedValueOnce(sentQuote())
      .mockResolvedValueOnce(sentQuote({ quote_status: 'ACCEPTED', quote_accepted_revision: 3,
        quote_accepted_at: '2026-12-14T12:00:00Z' }));
    acceptClientQuote.mockResolvedValue({ quote_status: 'ACCEPTED' });
    const onChanged = vi.fn();
    render(<ClientQuotePanel requestId="req-1" onChanged={onChanged} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Accept Quote' }));
    expect(acceptClientQuote).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Yes, accept' }));
    await waitFor(() => expect(acceptClientQuote).toHaveBeenCalledWith('req-1', 3));
    expect(acceptClientQuote.mock.calls[0]).toHaveLength(2);       // no client_id, nothing else
    expect(await screen.findByTestId('client-quote-accepted')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept Quote' })).not.toBeInTheDocument();
    expect(onChanged).toHaveBeenCalled();
  });

  test('a 409 reloads the latest quote instead of accepting', async () => {
    getClientQuote.mockResolvedValueOnce(sentQuote())
      .mockResolvedValueOnce(sentQuote({ quote_revision: 4, quote_amount_cents: 15000 }));
    acceptClientQuote.mockRejectedValue(httpError(409, 'Conflict'));
    render(<ClientQuotePanel requestId="req-1" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Accept Quote' }));
    fireEvent.click(screen.getByRole('button', { name: 'Yes, accept' }));
    expect(await screen.findByText(/just updated/i)).toBeInTheDocument();
    expect(await screen.findByTestId('client-quote-amount')).toHaveTextContent('$150.00');
    expect(acceptClientQuote).toHaveBeenCalledTimes(1);
  });

  test('decline sends the optional reason', async () => {
    getClientQuote.mockResolvedValueOnce(sentQuote())
      .mockResolvedValueOnce(sentQuote({ quote_status: 'DECLINED' }));
    declineClientQuote.mockResolvedValue({ quote_status: 'DECLINED' });
    render(<ClientQuotePanel requestId="req-1" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Decline' }));
    fireEvent.change(screen.getByLabelText('Reason (optional)'), { target: { value: 'Dates changed' } });
    fireEvent.click(screen.getByRole('button', { name: 'Decline quote' }));
    await waitFor(() => expect(declineClientQuote).toHaveBeenCalledWith('req-1', 3, 'Dates changed'));
    expect(await screen.findByTestId('client-quote-status')).toHaveTextContent('Declined');
  });

  test('a load error offers retry', async () => {
    getClientQuote.mockRejectedValueOnce(httpError(500)).mockResolvedValueOnce(sentQuote());
    render(<ClientQuotePanel requestId="req-1" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByTestId('client-quote-amount')).toBeInTheDocument();
  });
});
