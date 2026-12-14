import { test, expect } from '@playwright/test';
import { installNetworkGuard, callsTo } from './support/network.js';
import { signInAs } from './support/session.js';
import { a11y, snap, expectNoExternalRequests } from './support/checks.js';

const today = () => new Date().toLocaleDateString('sv-SE');

const pendingBooking = () => ({
  PK: 'REQ#e2e-own-1', SK: 'CLIENT#e2e-client-1', entity_type: 'REQUEST', workflow_type: 'VISIT_BOOKING',
  request_id: 'e2e-own-1', client_id: 'e2e-client-1', status: 'PENDING_REVIEW', company_id: 'tog_and_dogs',
  client_name: 'E2E Client', pet_name: 'E2E Owner Pet', pet_names: 'E2E Owner Pet',
  service_type: 'WALK_30MIN', start_date: today(),
});

const assignedBooking = () => ({
  PK: 'REQ#e2e-staff-1', SK: 'CLIENT#e2e-client-2', entity_type: 'REQUEST', workflow_type: 'VISIT_BOOKING',
  request_id: 'e2e-staff-1', client_id: 'e2e-client-2', status: 'ASSIGNED', company_id: 'tog_and_dogs',
  client_name: 'E2E Client Two', pet_name: 'E2E Staff Pet', pet_names: 'E2E Staff Pet',
  service_type: 'WALK_30MIN', start_date: today(), worker_id: 'sitter@e2e.test', worker_name: 'Test Sitter',
  job_id: 'e2e-job-1',
});

const openRequestList = async (page, petName) => {
  await page.getByRole('button', { name: 'Request List' }).click();
  await page.getByRole('button', { name: /All Active/ }).first().click();
  await expect(page.getByText(petName).first()).toBeVisible();
};

test.describe('Owner dashboard', () => {
  test.beforeEach(async ({ page }) => { await signInAs(page, 'owner'); });

  test('approval blocked for Meet & Greet -> confirm -> client-level verify -> approve', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === 'mobile', 'request-list row actions are desktop-first; covered on desktop');
    let verified = false;
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/admin\/requests$/, respond: () => ({ status: 200, body: { requests: [pendingBooking()], lastKey: null } }) },
      { method: 'POST', path: /^\/admin\/review$/, respond: ({ body }) => {
        if (body.status === 'VERIFY_MEET_GREET') { verified = true; return { status: 200, body: { meet_and_greet_completed: true } }; }
        if (body.status === 'APPROVED' && !verified) {
          return { status: 409, body: { code: 'APPROVAL_BLOCKED_MEET_GREET',
            error: "The client's Meet & Greet must be marked completed before this booking can be approved." } };
        }
        return { status: 200, body: { message: 'Visit approved successfully.' } };
      } },
    ]);
    await page.goto('/admin');
    await openRequestList(page, 'E2E Owner Pet');
    await expect(page.getByRole('button', { name: '+ New Visit' })).toHaveCount(0);       // B2: hidden
    await page.getByRole('button', { name: /Actions for E2E Owner Pet/ }).click();
    await page.getByRole('button', { name: 'Approve', exact: true }).click();
    const prompt = page.getByTestId('mg-prompt');
    await expect(prompt).toBeVisible();
    await a11y(page, testInfo, 'owner-mg-prompt');
    await snap(page, testInfo, 'owner-mg-prompt');
    await prompt.getByRole('button', { name: /Yes, mark Meet & Greet completed/ }).click();
    await expect(prompt).toHaveCount(0);
    const verifies = callsTo(net.calls, 'POST', /^\/admin\/review$/).filter(c => c.body.status === 'VERIFY_MEET_GREET');
    expect(verifies).toHaveLength(1);
    expect(verifies[0].body).toEqual({ client_id: 'e2e-client-1', status: 'VERIFY_MEET_GREET' });   // no request_id
    await page.getByRole('button', { name: /Actions for E2E Owner Pet/ }).click();
    await page.getByRole('button', { name: 'Approve', exact: true }).click();
    await expect(page.getByText('Visit approved successfully.').first()).toBeVisible();
    expectNoExternalRequests(net.blocked);
  });

  test('approval blocked for the quote shows the reason, no Meet & Greet prompt', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === 'mobile', 'request-list row actions are desktop-first; covered on desktop');
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/admin\/requests$/, respond: () => ({ status: 200, body: { requests: [pendingBooking()], lastKey: null } }) },
      { method: 'POST', path: /^\/admin\/review$/, respond: () => ({ status: 409, body: { code: 'APPROVAL_BLOCKED_QUOTE',
        error: 'The client must accept the current quote (above $0) before this booking can be approved.' } }) },
    ]);
    await page.goto('/admin');
    await openRequestList(page, 'E2E Owner Pet');
    await page.getByRole('button', { name: /Actions for E2E Owner Pet/ }).click();
    await page.getByRole('button', { name: 'Approve', exact: true }).click();
    await expect(page.getByText(/must accept the current quote/).first()).toBeVisible();
    await expect(page.getByTestId('mg-prompt')).toHaveCount(0);
    await snap(page, testInfo, 'owner-quote-block');
    expectNoExternalRequests(net.blocked);
  });

  test('owner dashboard loads (desktop and phone)', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page, [
      { method: 'GET', path: /^\/admin\/requests$/, respond: () => ({ status: 200, body: { requests: [pendingBooking()], lastKey: null } }) },
    ]);
    await page.goto('/admin');
    await expect(page.getByRole('heading', { name: 'Master Scheduler' })).toBeVisible();
    await a11y(page, testInfo, 'owner-scheduler');
    await snap(page, testInfo, 'owner-scheduler');
    expectNoExternalRequests(net.blocked);
  });
});

test.describe('Staff visits', () => {
  test.beforeEach(async ({ page }) => { await signInAs(page, 'staff'); });

  const visitHandlers = (state) => ([
    { method: 'GET', path: /^\/admin\/requests$/, respond: () => ({ status: 200, body: { requests: [assignedBooking()], lastKey: null } }) },
    { method: 'GET', path: /^\/admin\/requests\/e2e-staff-1$/, respond: () => ({ status: 200, body: {
      ...assignedBooking(),
      job_completion_summary: { total: 1, completed: state.done ? 1 : 0, jobs: [{
        job_id: 'e2e-job-1', request_id: 'e2e-staff-1', occurrence_index: 1, occurrence_date: today(),
        status: state.done ? 'COMPLETED' : 'ASSIGNED', started_at: state.started ? `${today()}T09:00:00Z` : null,
        worker_id: 'sitter@e2e.test', worker_name: 'Test Sitter',
      }] },
    } }) },
    { method: 'POST', path: /^\/admin\/job\/start$/, respond: () => {
      if (state.forbid) return { status: 403, body: { error: 'You can only start visits assigned to you.' } };
      state.started = true; return { status: 200, body: { message: 'Visit started.' } };
    } },
    { method: 'POST', path: /^\/admin\/job\/complete$/, respond: () => { state.done = true; return { status: 200, body: { status: 'COMPLETED' } }; } },
  ]);

  test('staff sees only the Scheduler and can start then complete their visit', async ({ page }, testInfo) => {
    const state = { started: false, done: false };
    const net = await installNetworkGuard(page, visitHandlers(state));
    await page.goto('/admin');
    await expect(page.getByRole('heading', { name: 'Master Scheduler' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Request List' })).toHaveCount(0);
    await page.getByText('E2E Staff Pet').first().click();
    const panel = page.getByTestId('visit-execution-panel');
    await expect(panel).toBeVisible();
    await expect(page.getByText('Status & Lifecycle Actions')).toHaveCount(0);   // owner/admin only
    await a11y(page, testInfo, 'staff-visit');
    await snap(page, testInfo, 'staff-visit');
    await panel.getByRole('button', { name: /Start Visit 1/ }).click();
    await expect(panel.getByText(/In progress/)).toBeVisible();
    await panel.getByLabel('Visit notes (optional)').fill('Walked and fed.');
    await panel.getByRole('button', { name: /Complete Visit 1/ }).click();
    await expect(panel.getByText(/Completed/).first()).toBeVisible();
    const start = callsTo(net.calls, 'POST', /^\/admin\/job\/start$/);
    const complete = callsTo(net.calls, 'POST', /^\/admin\/job\/complete$/);
    expect(start.map(c => c.body)).toEqual([{ job_id: 'e2e-job-1', request_id: 'e2e-staff-1' }]);
    expect(complete.map(c => c.body)).toEqual([{ job_id: 'e2e-job-1', request_id: 'e2e-staff-1', visit_notes: 'Walked and fed.' }]);
    await snap(page, testInfo, 'staff-visit-completed');
    expectNoExternalRequests(net.blocked);
  });

  test('a visit assigned to someone else is refused with a clear message', async ({ page }, testInfo) => {
    const state = { started: false, done: false, forbid: true };
    const net = await installNetworkGuard(page, visitHandlers(state));
    await page.goto('/admin');
    await page.getByText('E2E Staff Pet').first().click();
    const panel = page.getByTestId('visit-execution-panel');
    await panel.getByRole('button', { name: /Start Visit 1/ }).click();
    await expect(panel.getByRole('alert')).toContainText('assigned to you');
    await snap(page, testInfo, 'staff-visit-403');
    expectNoExternalRequests(net.blocked);
  });
});
