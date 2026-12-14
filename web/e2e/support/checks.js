import { expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import path from 'node:path';

const OUTPUT_DIR = process.env.E2E_OUTPUT_DIR || 'e2e-results';

/**
 * Pre-existing CRITICAL axe findings found by the first run (2026-12-14), listed
 * explicitly so they are tracked as backlog instead of blocking, while any NEW
 * critical finding still fails. Each entry must match every affected node.
 * Backlog: give these controls accessible names (aria-label / <label htmlFor>).
 */
export const KNOWN_PREEXISTING_CRITICAL = [
  { id: 'select-name', where: 'Scheduler filter bar and dashboard timeframe/payment filters (MasterScheduler.jsx, AdminDashboard.jsx)',
    match: (target) => /(^|\s|>)\.staff-select$|\.filter-group(:nth-child\(\d+\))? > select$|\.payment-filter-wrapper > select$/.test(target) },
  { id: 'label', where: 'Request List select-all checkbox (AdminDashboard.jsx)',
    match: (target) => target === 'th:nth-child(1) > input[type="checkbox"]' },
];

const isKnown = (v) => {
  const known = KNOWN_PREEXISTING_CRITICAL.find(k => k.id === v.id);
  return Boolean(known) && v.targets.length > 0 && v.targets.every(known.match);
};

/** Full-page screenshot saved under <output>/screenshots/<project>/<name>.png */
export async function snap(page, testInfo, name) {
  const dir = path.join(OUTPUT_DIR, 'screenshots', testInfo.project.name);
  fs.mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
}

/**
 * axe scan (WCAG 2 A/AA). Fails on any CRITICAL violation that is not in the
 * explicit pre-existing list above; serious and lower are recorded in
 * <output>/a11y/<project>/<name>.json and as test annotations (backlog).
 */
export async function a11y(page, testInfo, name) {
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  const dir = path.join(OUTPUT_DIR, 'a11y', testInfo.project.name);
  fs.mkdirSync(dir, { recursive: true });
  const summary = results.violations.map(v => ({
    id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help,
    targets: v.nodes.map(n => n.target.join(' ')),
    html: v.nodes.map(n => n.html.slice(0, 160)),
  }));
  for (const v of summary) v.known_preexisting = v.impact === 'critical' && isKnown(v);
  fs.writeFileSync(path.join(dir, `${name}.json`), JSON.stringify(summary, null, 2));
  for (const v of summary) {
    testInfo.annotations.push({ type: `a11y-${v.impact}${v.known_preexisting ? '-known' : ''}`,
      description: `${name}: ${v.id} (${v.nodes}) ${v.help}` });
  }
  const newCritical = summary.filter(v => v.impact === 'critical' && !v.known_preexisting)
    .map(({ id, nodes, help, targets }) => ({ id, nodes, help, targets }));
  expect(newCritical, `new critical accessibility violations on ${name}`).toEqual([]);
  return summary;
}

/** No request may have tried to leave the local machine. */
export function expectNoExternalRequests(blocked) {
  expect(blocked, 'requests to non-local hosts were attempted').toEqual([]);
}

/** No horizontal page scroll at the current viewport. */
export async function expectNoHorizontalOverflow(page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, 'page is wider than the viewport').toBeLessThanOrEqual(1);
}
