import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  formatBookingPetDisplay,
  formatBookingWindow,
  formatPaymentRequirementLabel,
  formatWindowIdLabel,
  resolvePaymentBadge,
  resolvePetNames,
} from '../src/utils/bookingDisplay.js';
import ClientPortal from '../src/components/ClientPortal';
import CareCard from '../src/components/CareCard';
import MasterScheduler from '../src/components/MasterScheduler';
import AdminQuoteEditor from '../src/components/AdminQuoteEditor';
import { getEffectiveRole, getSession } from '../src/api/auth';
import { getClientRequests } from '../src/api/client';

vi.mock('../src/api/auth', () => ({
  getSession: vi.fn(),
  signIn: vi.fn(),
  getEffectiveRole: vi.fn(),
}));

vi.mock('../src/api/client', () => ({
  getClientRequests: vi.fn(),
  requestCancellation: vi.fn(),
  createPaymentSession: vi.fn(),
  sendPaymentEmail: vi.fn(),
  updateAdminRequestQuote: vi.fn(),
  sendAdminRequestQuote: vi.fn(),
}));

vi.mock('../src/components/UserProfile', () => ({
  default: () => null,
}));

describe('AG-2 web bookingDisplay utilities', () => {
  it('resolves pet names across string, comma-separated string, array, and pets[] shapes', () => {
    expect(resolvePetNames({ pet_name: 'Bella' })).toBe('Bella');
    expect(resolvePetNames({ pet_names: 'Bella, Max' })).toBe('Bella, Max');
    expect(resolvePetNames({ pet_names: ['Bella', ' Max '] })).toBe('Bella, Max');
    expect(resolvePetNames({ pets: [{ name: 'Milo' }, { pet_name: 'Otis' }] })).toBe('Milo, Otis');
    expect(resolvePetNames({ pet_name: '', pet_names: '   ', pets: [{ name: '' }] })).toBeNull();
    expect(formatBookingPetDisplay({})).toBe('Pet not listed');
  });

  it('uses authoritative shared service windows and never displays stale 10 AM-2 PM ranges or coerces missing to Anytime', () => {
    expect(formatWindowIdLabel('MORNING')).toBe('Morning (6:30 AM–9:30 AM)');
    expect(formatWindowIdLabel('MIDDAY')).toBe('Mid-day (10:30 AM–3:30 PM)');
    expect(formatWindowIdLabel('EVENING')).toBe('Evening (6:00 PM–9:30 PM)');
    expect(formatWindowIdLabel('ANYTIME')).toBe('Anytime');
    expect(formatWindowIdLabel('AFTERNOON')).toBe('Afternoon');
    expect(formatWindowIdLabel('Custom 1:00 PM arrival')).toBe('Custom 1:00 PM arrival');

    expect(formatBookingWindow({ service_type: 'WALK_30MIN', visit_windows: ['MIDDAY'] }))
      .toBe('Mid-day (10:30 AM–3:30 PM)');
    expect(formatBookingWindow({ service_type: 'OVERNIGHT' }))
      .toBe('9:00 PM–7:00 AM next morning');
    expect(formatBookingWindow({ service_type: 'WALK_30MIN' }))
      .toBe('Schedule not specified');
    expect(formatBookingWindow({ service_type: 'WALK_30MIN' }, null, { fallback: '' }))
      .toBe('');
  });

  it('formats payment labels accurately for NONE, NOT_REQUIRED, unpaid, paid, refunded, and unknown states', () => {
    expect(formatPaymentRequirementLabel('NONE')).toBe('No payment required');
    expect(formatPaymentRequirementLabel('DEPOSIT')).toBe('Deposit required');
    expect(formatPaymentRequirementLabel('FULL')).toBe('Full payment required');

    expect(resolvePaymentBadge({ payment_requirement: 'NONE' }).label).toBe('No payment required');
    expect(resolvePaymentBadge({ payment_requirement: 'NONE', payment_status: 'UNPAID' }).label).toBe('No payment required');
    expect(resolvePaymentBadge({ payment_status: 'NOT_REQUIRED' }).label).toBe('No payment required');
    expect(resolvePaymentBadge({ payment_requirement: 'FULL', payment_status: 'UNPAID' }).label).toBe('Unpaid');
    expect(resolvePaymentBadge({ payment_status: 'PAID' }).label).toBe('Paid');
    expect(resolvePaymentBadge({ payment_status: 'PARTIALLY_PAID' }).label).toBe('Partially Paid');
    expect(resolvePaymentBadge({ payment_status: 'REFUNDED' }).label).toBe('Refunded');
    expect(resolvePaymentBadge({ payment_status: 'PAYMENT_LINK_SENT' }).label).toBe('Payment Link Sent');
    expect(resolvePaymentBadge({ payment_status: 'CUSTOM_FUTURE_STATE' }).label).toBe('Payment Status: CUSTOM_FUTURE_STATE');
  });
});

describe('AG-2 web component parity regressions', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getSession.mockResolvedValue({ idToken: { payload: { email: 'client@example.test' } } });
    getEffectiveRole.mockReturnValue('client');
  });

  it('ClientPortal renders canonical Mid-day range, preserves missing window without Anytime coercion, and formats array pet names', async () => {
    getClientRequests.mockResolvedValue({
      requests: [
        {
          PK: 'REQ#midday-1',
          request_id: 'midday-1',
          client_id: 'client-1',
          status: 'APPROVED',
          service_type: 'WALK_30MIN',
          start_date: '2035-03-10',
          visit_windows: ['MIDDAY'],
          pets: [{ name: 'Biscuit' }, { name: 'Clover' }],
        },
        {
          PK: 'REQ#missing-win-2',
          request_id: 'missing-win-2',
          client_id: 'client-1',
          status: 'PENDING_REVIEW',
          service_type: 'CHECK_IN',
          start_date: '2035-03-11',
          pet_names: 'Mochi',
        },
      ],
    });

    render(<ClientPortal />);

    expect(await screen.findByText('Biscuit, Clover')).toBeInTheDocument();
    expect(screen.getByText(/Mid-day \(10:30 AM–3:30 PM\)/)).toBeInTheDocument();
    expect(screen.queryByText(/10 AM–2 PM/)).not.toBeInTheDocument();

    const secondCard = screen.getByText('Mochi').closest('.booking-card');
    expect(secondCard).toHaveTextContent('Schedule not specified');
    expect(secondCard).not.toHaveTextContent('Anytime');
  });

  it('CareCard shows canonical Mid-day window and "No payment required" when payment_requirement is NONE', () => {
    render(
      <CareCard
        pet={{
          pet_id: 'pet-1',
          client_id: 'client-1',
          name: 'Biscuit',
          service_type: 'WALK_30MIN',
          status: 'APPROVED',
          _originItem: {
            request_id: 'req-1',
            client_id: 'client-1',
            service_type: 'WALK_30MIN',
            status: 'APPROVED',
            visit_windows: ['MIDDAY'],
            payment_requirement: 'NONE',
            payment_status: 'UNPAID',
          },
        }}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="owner"
      />
    );

    fireEvent.click(screen.getByText('Visit Details'));
    expect(screen.getByText('Mid-day (10:30 AM–3:30 PM)')).toBeInTheDocument();
    expect(screen.queryByText('ANYTIME')).not.toBeInTheDocument();

    fireEvent.click(screen.getByText('Meet & Greet / Quote'));
    expect(screen.getByText('No payment required')).toBeInTheDocument();
    expect(screen.queryByText('Unpaid / Not Set')).not.toBeInTheDocument();
  });

  it('CareCard preserves Unpaid badge when payment_requirement is FULL', () => {
    render(
      <CareCard
        pet={{
          pet_id: 'pet-2',
          client_id: 'client-1',
          name: 'Mochi',
          service_type: 'WALK_30MIN',
          status: 'APPROVED',
          _originItem: {
            request_id: 'req-2',
            client_id: 'client-1',
            service_type: 'WALK_30MIN',
            status: 'APPROVED',
            payment_requirement: 'FULL',
            payment_status: 'UNPAID',
          },
        }}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="owner"
      />
    );

    fireEvent.click(screen.getByText('Meet & Greet / Quote'));
    expect(screen.getByText('Unpaid')).toBeInTheDocument();
  });

  it('MasterScheduler shows canonical Mid-day clock range without rendering empty fallback on legacy jobs', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-01-05T12:00:00'));
    try {
      const { container } = render(
        <MasterScheduler
          items={[
            {
              PK: 'JOB#midday',
              status: 'ASSIGNED',
              client_name: 'Client A',
              pet_name: 'Biscuit',
              start_date: '2030-01-05',
              service_type: 'CHECK_IN',
              occurrence_window: 'MIDDAY',
            },
            {
              PK: 'JOB#legacy',
              status: 'ASSIGNED',
              client_name: 'Client B',
              pet_name: 'Mochi',
              start_date: '2030-01-05',
              service_type: 'DOG_WALKING',
            },
          ]}
          onReview={vi.fn()}
          onSelectPet={vi.fn()}
        />
      );

      expect(container).toHaveTextContent('Mid-day (10:30 AM–3:30 PM)');
      expect(container).not.toHaveTextContent('Schedule not specified');
    } finally {
      vi.useRealTimers();
    }
  });

  it('AdminQuoteEditor readonly view renders human-readable "No payment required" for NONE', () => {
    render(
      <AdminQuoteEditor
        request={{
          request_id: 'req-ro-1',
          quote_status: 'NOT_REQUIRED',
          quote_amount_cents: 0,
          currency: 'USD',
          payment_requirement: 'NONE',
        }}
        userRole="owner"
        onQuoteUpdated={vi.fn()}
      />
    );

    expect(screen.getByTestId('aqe-display-only')).toBeInTheDocument();
    expect(screen.getByText(/No payment required/)).toBeInTheDocument();
  });
});
