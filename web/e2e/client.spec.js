import { test, expect } from '@playwright/test';
import { installNetworkGuard, callsTo } from './support/network.js';
import { signInAs } from './support/session.js';
import { a11y, snap, expectNoExternalRequests, expectNoHorizontalOverflow } from './support/checks.js';

const BOOKING = {
  PK: 'REQ#e2e-req-1', SK: 'CLIENT#e2e-client-1', request_id: 'e2e-req-1', client_id: 'e2e-client-1',
  status: 'QUOTE_SENT', workflow_type: 'VISIT_BOOKING', pet_names: 'E2E Pet', service_type: 'WALK_30MIN',
  start_date: '2030-01-05', end_date: '2030-01-06', selected_dates: ['2030-01-05', '2030-01-06'],
};
const quote = (over = {}) => ({
  request_id: 'e2e-req-1', quote_status: 'SENT', quote_revision: 3, quote_amount_cents: 12500,
  currency: 'USD', payment_requirement: 'NONE', quote_notes_client: 'Two walks.', ...over,
});

test.describe('Client portal', () => {
  test.beforeEach(async ({ page }) => { await signInAs(page, 'client'); });

  test('client accepts a sent quote; only the seen revision is sent', async ({ page }, testInfo) => {
    let current = quote();
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/client\/requests$/, respond: () => ({ status: 200, body: { requests: [BOOKING] } }) },
      { method: 'GET', path: /^\/client\/quotes\/e2e-req-1$/, respond: () => ({ status: 200, body: current }) },
      { method: 'POST', path: /^\/client\/quotes\/e2e-req-1\/accept$/, respond: ({ body }) => {
        current = quote({ quote_status: 'ACCEPTED', quote_accepted_revision: body.expected_revision,
          quote_accepted_at: '2030-01-01T12:00:00Z' });
        return { status: 200, body: { quote_status: 'ACCEPTED' } };
      } },
    ]);
    await page.goto('/my-bookings');
    const panel = page.getByTestId('client-quote-panel');
    await expect(panel.getByTestId('client-quote-amount')).toContainText('$125.00');
    await expectNoHorizontalOverflow(page);
    await a11y(page, testInfo, 'client-quote-sent');
    await snap(page, testInfo, 'client-quote-sent');
    await panel.getByRole('button', { name: 'Accept Quote' }).click();
    await panel.getByRole('button', { name: 'Yes, accept' }).click();
    await expect(page.getByTestId('client-quote-accepted')).toBeVisible();
    const accepts = callsTo(net.calls, 'POST', /\/accept$/);
    expect(accepts).toHaveLength(1);
    expect(accepts[0].body).toEqual({ expected_revision: 3 });
    expect(accepts[0].authorization).toBe(true);
    await snap(page, testInfo, 'client-quote-accepted');
    expectNoExternalRequests(net.blocked);
  });

  test('a quote changed by the business (409) is reloaded, not accepted', async ({ page }, testInfo) => {
    let current = quote();
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/client\/requests$/, respond: () => ({ status: 200, body: { requests: [BOOKING] } }) },
      { method: 'GET', path: /^\/client\/quotes\/e2e-req-1$/, respond: () => ({ status: 200, body: current }) },
      { method: 'POST', path: /\/accept$/, respond: () => {
        current = quote({ quote_revision: 4, quote_amount_cents: 15000 });
        return { status: 409, body: { error: 'Conflict: the quote changed since it was loaded; reload and retry' } };
      } },
    ]);
    await page.goto('/my-bookings');
    const panel = page.getByTestId('client-quote-panel');
    await panel.getByRole('button', { name: 'Accept Quote' }).click();
    await panel.getByRole('button', { name: 'Yes, accept' }).click();
    await expect(page.getByText(/just updated/i)).toBeVisible();
    await expect(panel.getByTestId('client-quote-amount')).toContainText('$150.00');
    await snap(page, testInfo, 'client-quote-409');
    expectNoExternalRequests(net.blocked);
  });

  test('a failed bookings load shows an error with retry, then recovers', async ({ page }, testInfo) => {
    let fail = true;
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/client\/requests$/, respond: () => (fail
        ? { status: 500, body: { error: 'Internal error' } }
        : { status: 200, body: { requests: [] } }) },
    ]);
    await page.goto('/my-bookings');
    await expect(page.getByTestId('bookings-load-error')).toBeVisible();
    await expect(page.getByText('No bookings yet')).toHaveCount(0);
    await a11y(page, testInfo, 'client-load-error');
    await snap(page, testInfo, 'client-load-error');
    fail = false;
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByText('No bookings yet')).toBeVisible();
    await snap(page, testInfo, 'client-empty');
    expectNoExternalRequests(net.blocked);
  });

  test('signed-in clients do not see the sign-in-first notice on /book', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/book');
    await expect(page.getByRole('heading', { name: "Let's get started" })).toBeVisible();
    await expect(page.getByTestId('signin-first-notice')).toHaveCount(0);
    await snap(page, testInfo, 'book-signed-in');
    expectNoExternalRequests(net.blocked);
  });
});
