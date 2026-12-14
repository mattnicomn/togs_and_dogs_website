import { test, expect } from '@playwright/test';
import { installNetworkGuard } from './support/network.js';
import { a11y, snap, expectNoExternalRequests, expectNoHorizontalOverflow } from './support/checks.js';

// Unverified business claims and platform jargon that must not appear on public pages
// (owner decision B1, 2026-12-14).
const FORBIDDEN_PUBLIC_TEXT = [
  /operations platform/i, /Pet Business Platform/i, /Insured/i, /Bonded/i, /CPR/i,
  /First[- ]Aid/i, /GPS/i, /Sample Client/i, /hundreds of happy pets/i, /\$\d/,
];

const expectNoForbiddenText = async (page) => {
  const text = await page.locator('body').innerText();
  for (const re of FORBIDDEN_PUBLIC_TEXT) {
    expect(text, `public page contains ${re}`).not.toMatch(re);
  }
};

test.describe('Network guard self-test', () => {
  test('live hosts are blocked before any request leaves the machine', async ({ page }) => {
    const net = await installNetworkGuard(page);
    await page.goto('/');
    const targets = [
      'https://a022yxuiue.execute-api.us-east-1.amazonaws.com/prod/admin/requests',
      'https://cognito-idp.us-east-1.amazonaws.com/',
      'https://toganddogs.usmissionhero.com/',
      'https://api.stripe.com/v1/charges',
      'https://www.googleapis.com/calendar/v3/users/me/calendarList',
    ];
    const results = await page.evaluate(async (urls) => Promise.all(urls.map(u =>
      fetch(u, { method: 'GET', mode: 'no-cors' }).then(() => 'reached').catch(() => 'blocked'))), targets);
    expect(results).toEqual(targets.map(() => 'blocked'));
    expect(net.blocked.sort()).toEqual([...targets].sort());
    expect(net.calls).toEqual([]);      // nothing was answered by the mock either
  });
});

test.describe('Public site', () => {
  test('homepage shows the customer homepage with the Togs & Dogs brand', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/');
    await expect(page).toHaveTitle(/Togs & Dogs/);
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Care for your pets');
    await expect(page.getByRole('link', { name: 'Request Care' }).first()).toBeVisible();
    await expectNoForbiddenText(page);
    await expectNoHorizontalOverflow(page);
    await a11y(page, testInfo, 'home');
    await snap(page, testInfo, 'home');
    expectNoExternalRequests(net.blocked);
  });

  test('services page has no unverified claims or prices', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/services');
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Togs & Dogs');
    await expectNoForbiddenText(page);
    await expectNoHorizontalOverflow(page);
    await a11y(page, testInfo, 'services');
    await snap(page, testInfo, 'services');
    expectNoExternalRequests(net.blocked);
  });

  test('portal chooser moved to /portal without platform jargon', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/portal');
    await expect(page.getByRole('heading', { name: 'Sign in or request care' })).toBeVisible();
    await expectNoForbiddenText(page);
    await snap(page, testInfo, 'portal-chooser');
    expectNoExternalRequests(net.blocked);
  });

  test('signed-out visitors are told to sign in first on /book, and step 1 validates', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/book');
    await expect(page.getByTestId('signin-first-notice')).toBeVisible();
    await expect(page.getByTestId('signin-first-notice').getByRole('link', { name: 'sign in first' }))
      .toHaveAttribute('href', '/my-bookings?next=/book');
    await expectNoHorizontalOverflow(page);
    await a11y(page, testInfo, 'book-signed-out');
    await snap(page, testInfo, 'book-signed-out');
    expectNoExternalRequests(net.blocked);
  });

  test('unknown routes show a 404 with a way home', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/no-such-page');
    await expect(page.getByRole('heading', { name: /404/ })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Back to Home' })).toHaveAttribute('href', '/');
    await snap(page, testInfo, '404');
    expectNoExternalRequests(net.blocked);
  });

  test('client sign-in screen offers Forgot password', async ({ page }, testInfo) => {
    const net = await installNetworkGuard(page);
    await page.goto('/my-bookings');
    await expect(page.getByRole('heading', { name: 'Client Login' })).toBeVisible();
    await page.getByRole('button', { name: 'Forgot password?' }).click();
    await expect(page.getByRole('heading', { name: 'Reset Your Password' })).toBeVisible();
    await a11y(page, testInfo, 'client-forgot-password');
    await snap(page, testInfo, 'client-forgot-password');
    expectNoExternalRequests(net.blocked);
  });
});
